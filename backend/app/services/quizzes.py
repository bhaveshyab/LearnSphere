"""Quiz generation and grading."""
import logging

from sqlalchemy import select

from ..models import Course, DocumentChunk, Lesson, Quiz, QuizQuestion
from .ai import AIOutputError, AIUnavailable, ai_status, require_json
from .courses import _chunks_for_plan, _normalize_question, _question_payload, collect_citations, course_doc_ids
from .question_bank import clip, evaluate_answer, make_questions

logger = logging.getLogger("learnsphere.quizzes")

ALL_TYPES = ["mcq", "true_false", "fill_blank", "short_answer", "conceptual", "application"]


class _VirtualChunk:
    """Read-only stand-in for a document chunk, built from lesson text.

    Saved curated courses and shared courses have no private source chunks, so a
    quiz for them is built from the lesson content itself.
    """

    def __init__(self, label: str, content: str):
        self.id = None
        self.document_id = None
        self.label = label
        self.content = content
        self.locator = {}


def _virtual_chunks(lessons: list[Lesson]) -> list[_VirtualChunk]:
    out: list[_VirtualChunk] = []
    for lesson in lessons:
        content = lesson.content or {}
        parts: list[str] = []
        intro = content.get("introduction") or {}
        if isinstance(intro, dict) and intro.get("text"):
            parts.append(str(intro["text"]))
        for key in ("explanation", "examples", "takeaways"):
            for block in content.get(key) or []:
                if isinstance(block, dict) and block.get("text"):
                    parts.append(str(block["text"]))
        for kc in content.get("key_concepts") or []:
            if isinstance(kc, dict) and kc.get("definition"):
                parts.append(str(kc["definition"]))
        apps = content.get("applications") or {}
        if isinstance(apps, dict) and apps.get("text"):
            parts.append(str(apps["text"]))
        text = "\n".join(p.strip() for p in parts if p and p.strip())
        if text:
            out.append(_VirtualChunk(lesson.title or "Lesson", text))
    return out


def _course_virtual_chunks(db, user_id: str, course: Course) -> list[_VirtualChunk]:
    lessons = db.scalars(select(Lesson).where(Lesson.course_id == course.id, Lesson.user_id == user_id)
                         .order_by(Lesson.position)).all()
    return _virtual_chunks(list(lessons))


def gather_chunks(db, user_id: str, *, course_id: str | None = None, lesson_id: str | None = None,
                  document_id: str | None = None) -> list[DocumentChunk | _VirtualChunk]:
    ids: list[str] = []
    if lesson_id:
        lesson = db.get(Lesson, lesson_id)
        if not lesson:
            return []
        course = db.get(Course, lesson.course_id)
        if not course or course.user_id != user_id:
            return []
        for c in collect_citations(lesson.content or {}):
            if c.get("chunk_id"):
                ids.append(c["chunk_id"])
        if ids:
            unique = list(dict.fromkeys(ids))
            chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_(unique),
                                                            DocumentChunk.user_id == user_id)).all()
            if chunks:
                return list(chunks)
        docs = course_doc_ids(course)
        if docs:
            chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.user_id == user_id,
                                                            DocumentChunk.document_id.in_(docs))
                                .order_by(DocumentChunk.chunk_index)).all()
            if chunks:
                return list(chunks)
        return _virtual_chunks([lesson])
    if course_id:
        course = db.get(Course, course_id)
        if not course or course.user_id != user_id:
            return []
        docs = course_doc_ids(course)
        if docs:
            chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.user_id == user_id,
                                                            DocumentChunk.document_id.in_(docs))
                                .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)).all()
            if chunks:
                return list(chunks)
        return _course_virtual_chunks(db, user_id, course)
    if document_id:
        return list(db.scalars(select(DocumentChunk).where(DocumentChunk.user_id == user_id,
                                                           DocumentChunk.document_id == document_id)
                               .order_by(DocumentChunk.chunk_index)).all())
    return []


async def generate_questions_ai(chunks, count: int, difficulty: str, types: list[str] | None = None) -> list[dict]:
    refs = chunks[:20]
    num_map = {i + 1: type("R", (), {"id": getattr(c, "id", None), "document_id": getattr(c, "document_id", None),
                                      "label": getattr(c, "label", None) or "Source", "content": getattr(c, "content", "") or "",
                                      "locator": getattr(c, "locator", None) or {}})() for i, c in enumerate(refs)}
    wanted = types or ALL_TYPES
    system = ("You write source-grounded quiz questions. Each question must be answerable ONLY from its cited source. "
              "Use source_ids with valid numbers. Never invent citations. Return only valid JSON.")
    user = f"""Create {count} questions at {difficulty} difficulty.
Allowed types: {', '.join(wanted)}. Use a mix. Include at least one conceptual and one application question when allowed.
SOURCES:
{_chunks_for_plan([type("R", (), {"label": getattr(c, "label", "Source"), "content": getattr(c, "content", "")})() for c in refs], 6500)}
VALID SOURCE IDS: 1..{len(refs)}
Return JSON: {{"questions":[
{{"type":"mcq","prompt":"...","options":["...","...","...","..."],"answer_index":0,"explanation":"...","concept":"...","source_ids":[1]}},
{{"type":"true_false","prompt":"...","answer":true,"explanation":"...","concept":"...","source_ids":[1]}},
{{"type":"fill_blank","prompt":"... _____ ...","answer":"word","explanation":"...","concept":"...","source_ids":[1]}},
{{"type":"short_answer|conceptual|application","prompt":"...","answer":"reference answer","keywords":["key","ideas"],"explanation":"...","concept":"...","source_ids":[1]}}
]}}"""
    data = await require_json([{"role": "system", "content": system}, {"role": "user", "content": user}], temperature=0.3)
    raw_qs = data.get("questions") if isinstance(data, dict) else data
    out = []
    for q in raw_qs or []:
        nq = _normalize_question(q, num_map)
        if nq and (not types or nq["type"] in types or len(types) >= 5):
            out.append(nq)
    return out[:count]


async def build_questions(db, user, chunks, *, count: int = 5, difficulty: str = "adaptive",
                          types: list[str] | None = None, prefer: str = "auto") -> tuple[list[dict], str, str]:
    """Return (questions, mode, note)."""
    count = max(1, min(20, int(count or 5)))
    if prefer != "extractive":
        status = await ai_status()
        if status["reachable"] and status["model_available"]:
            try:
                qs = await generate_questions_ai(chunks, count, difficulty, types)
                if qs:
                    return qs, "ai", f"Generated with Ollama ({status['model']}) and checked against your source chunks."
                if prefer == "ollama":
                    raise AIUnavailable("The model returned no usable questions.")
            except (AIUnavailable, AIOutputError) as exc:
                if prefer == "ollama":
                    raise AIUnavailable(f"AI quiz generation failed: {exc}") from exc
        elif prefer == "ollama":
            raise AIUnavailable(status["message"])
    allowed = [t for t in (types or ["mcq", "true_false", "fill_blank", "short_answer"])
               if t in ("mcq", "true_false", "fill_blank", "short_answer")]
    if not allowed:
        allowed = ["mcq", "true_false", "fill_blank", "short_answer"]
    qs = make_questions(chunks, count=count, types=allowed, seed=23 + count)
    note = ("Built with the local extractive question builder (no LLM used). "
            "Each question is tied to an exact source sentence." if prefer != "ollama" else "Built locally.")
    return qs, "extractive", note


def create_quiz(db, user, chunks, *, title: str, count: int, difficulty: str, types: list[str] | None,
                course_id: str | None = None, lesson_id: str | None = None, document_id: str | None = None,
                mode: str = "extractive") -> Quiz:
    quiz = Quiz(user_id=user.id, course_id=course_id, lesson_id=lesson_id, document_id=document_id,
                title=title[:280], difficulty=difficulty, mode=mode)
    db.add(quiz)
    db.flush()
    for i, q in enumerate(chunks):
        db.add(QuizQuestion(quiz_id=quiz.id, **_question_payload(q, i)))
    return quiz


def check_question(question: QuizQuestion, answer) -> dict:
    res = evaluate_answer(question, answer)
    return {**res, "question_id": question.id, "correct_answer": question.answer,
            "explanation": question.explanation, "source_label": question.source_label,
            "source_quote": question.source_quote, "source_chunk_id": question.source_chunk_id}


def grade_quiz(questions: list[QuizQuestion], answers: dict) -> dict:
    detail = []
    total_score = 0.0
    correct_count = 0
    weak = set()
    for q in questions:
        res = check_question(q, answers.get(q.id))
        total_score += res["score"]
        if res["correct"]:
            correct_count += 1
        elif q.concept:
            weak.add(q.concept)
        detail.append({"question_id": q.id, **res})
    max_score = float(len(questions))
    return {
        "score": round(total_score, 2),
        "max_score": max_score,
        "correct_count": correct_count, "total": len(questions),
        "weak_concepts": sorted(weak)[:6], "details": detail,
    }


def attempt_percent(attempt) -> float:
    return round(100 * attempt.correct_count / attempt.total, 1) if attempt.total else 0.0
