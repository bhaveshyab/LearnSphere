"""Grounded course generation.

LLM output is requested as strict JSON, validated, and every citation is mapped
back to a real source chunk. When Ollama is not available the deterministic
extractive builder is used and clearly labelled.
"""
import asyncio
import logging
import re
from dataclasses import dataclass, field

from sqlalchemy import delete, select 

from ..config import settings
from ..database import SessionLocal
from ..models import (
    Chapter, Course, DocumentChunk, Flashcard, FlashcardDeck, Lesson, LessonSource,
    PracticalAction, Quiz, QuizQuestion, ReviewSchedule,
)
from .ai import AIOutputError, AIUnavailable, LANGUAGE_NAMES, ai_status, ollama_chat, parse_json_output
from .question_bank import clip, make_flashcards, make_questions, sentences, top_terms

logger = logging.getLogger("learnsphere.courses")


@dataclass
class SourceRef:
    id: str | None = None
    document_id: str | None = None
    label: str = "Source"
    content: str = ""
    locator: dict = field(default_factory=dict)


def to_ref(chunk) -> SourceRef:
    return SourceRef(id=chunk.id, document_id=chunk.document_id, label=chunk.label or "Source",
                     content=chunk.content or "", locator=chunk.locator or {})


def citation_for(ref: SourceRef, quote: str | None = None) -> dict:
    return {"chunk_id": ref.id, "document_id": ref.document_id, "label": ref.label,
            "quote": clip(quote or ref.content, 460), "locator": ref.locator or {}}


def _source_citation(ref: SourceRef, sentence: str | None = None) -> dict:
    return citation_for(ref, sentence)


def _block(text: str, cites: list[dict], supplementary: bool = False) -> dict:
    return {"text": (text or "").strip(), "citations": [c for c in cites if c], "supplementary": supplementary}


def _valid_cites(ids, num_map: dict[int, SourceRef]) -> list[dict]:
    cites: list[dict] = []
    seen = set()
    if not isinstance(ids, list):
        ids = [ids] if ids is not None else []
    for raw in ids:
        try:
            n = int(raw)
        except (TypeError, ValueError):
            continue
        ref = num_map.get(n)
        if ref is None or n in seen:
            continue
        seen.add(n)
        cites.append(citation_for(ref))
    return cites


def _normalize_question(q: dict, num_map: dict[int, SourceRef] | None = None, fallback_ref: SourceRef | None = None) -> dict | None:
    if not isinstance(q, dict):
        return None
    qtype = str(q.get("type") or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {"multiple_choice": "mcq", "multiplechoice": "mcq", "tf": "true_false", "truefalse": "true_false",
               "fill_in_the_blank": "fill_blank", "fill_in_blank": "fill_blank", "fill_in_blanks": "fill_blank",
               "short": "short_answer", "shortanswer": "short_answer", "concept": "conceptual", "applied": "application"}
    qtype = aliases.get(qtype, qtype)
    if qtype not in ("mcq", "true_false", "fill_blank", "short_answer", "conceptual", "application"):
        return None
    prompt = str(q.get("prompt") or "").strip()
    if len(prompt) < 8:
        return None
    cites = _valid_cites(q.get("source_ids") or q.get("citations_ids") or [], num_map or {})
    if not cites and fallback_ref is not None:
        cites = [citation_for(fallback_ref, q.get("source_quote") or None)]
    src = cites[0] if cites else {}
    item = {
        "type": qtype, "prompt": prompt, "concept": str(q.get("concept") or "")[:160],
        "source_chunk_id": src.get("chunk_id"), "source_label": src.get("label", ""),
        "source_quote": src.get("quote", ""), "source_document_id": src.get("document_id"),
        "explanation": str(q.get("explanation") or "").strip(),
    }
    if qtype == "mcq":
        options = q.get("options")
        if not isinstance(options, list) or len(options) < 2:
            return None
        options = [str(o).strip() for o in options][:6]
        ans = q.get("answer_index", q.get("answer"))
        if isinstance(q.get("answer"), dict):
            ans = q["answer"].get("answer_index", q["answer"].get("answer"))
        try:
            idx = int(ans)
        except (TypeError, ValueError):
            txt = str(ans or "").strip().lower()
            idx = next((i for i, o in enumerate(options) if o.lower() == txt), -1)
        if not (0 <= idx < len(options)):
            return None
        item["options"] = options
        item["answer"] = {"answer_index": idx, "answer": options[idx]}
    elif qtype == "true_false":
        ans = q.get("answer")
        if isinstance(ans, dict):
            ans = ans.get("answer")
        if isinstance(ans, str):
            ans = ans.strip().lower() in ("true", "yes", "1", "correct")
        if not isinstance(ans, bool):
            return None
        item["options"] = ["True", "False"]
        item["answer"] = {"answer": ans}
    elif qtype == "fill_blank":
        ans = q.get("answer")
        acceptable = []
        if isinstance(ans, dict):
            acceptable = ans.get("acceptable") or []
            ans = ans.get("answer") or (acceptable[0] if acceptable else "")
        if not str(ans).strip():
            return None
        item["options"] = []
        item["answer"] = {"answer": str(ans).strip(), "acceptable": [str(a).strip() for a in acceptable] or [str(ans).strip()]}
    else:
        ans = q.get("answer")
        keywords = q.get("keywords") or []
        if isinstance(ans, dict):
            keywords = ans.get("keywords") or keywords
            ans = ans.get("reference") or ans.get("answer") or ""
        if not str(ans).strip():
            return None
        kws = [str(k).strip() for k in keywords if str(k).strip()][:5]
        if not kws:
            kws = top_terms(str(ans), 3)
        item["options"] = []
        item["answer"] = {"reference": str(ans).strip(), "keywords": kws}
    if not item["explanation"]:
        item["explanation"] = f"See the source: “{item['source_quote']}”" if item["source_quote"] else "Compare with the source evidence."
    return item


def _normalize_flashcard(card: dict, num_map: dict[int, SourceRef]) -> dict | None:
    if not isinstance(card, dict):
        return None
    front, back = str(card.get("front") or "").strip(), str(card.get("back") or "").strip()
    if len(front) < 4 or len(back) < 4:
        return None
    cites = _valid_cites(card.get("source_ids") or [], num_map)
    src = cites[0] if cites else {}
    return {"front": front[:600], "back": back[:1600], "concept": str(card.get("concept") or "")[:160],
            "source_chunk_id": src.get("chunk_id"), "source_label": src.get("label", ""), "source_quote": src.get("quote", "")}


def normalize_ai_lesson_content(data: dict, num_map: dict[int, SourceRef], refs: list[SourceRef], fallback: dict) -> dict:
    """Validate LLM JSON and map source_ids to real chunks. Missing sections use grounded fallbacks."""
    if not isinstance(data, dict):
        data = {}
    intro_raw = data.get("introduction")
    if isinstance(intro_raw, dict):
        intro = _block(str(intro_raw.get("text") or ""), _valid_cites(intro_raw.get("source_ids") or [], num_map))
    elif isinstance(intro_raw, str):
        intro = _block(intro_raw, [])
    else:
        intro = fallback["introduction"]
    if not intro.get("text"):
        intro = fallback["introduction"]

    objectives = [str(o).strip() for o in (data.get("objectives") or []) if str(o).strip()][:6] or fallback["objectives"]

    def norm_blocks(value, fb):
        out = []
        if isinstance(value, dict):
            value = [value]
        if not isinstance(value, list):
            return fb
        for b in value:
            if isinstance(b, str):
                if b.strip():
                    out.append(_block(b, []))
            elif isinstance(b, dict):
                text = str(b.get("text") or "").strip()
                if text:
                    out.append(_block(text, _valid_cites(b.get("source_ids") or b.get("source_ids_used") or [], num_map)))
        return out or fb

    explanation = norm_blocks(data.get("explanation"), fallback["explanation"])

    concepts = []
    for c in (data.get("key_concepts") or []):
        if not isinstance(c, dict):
            continue
        term = str(c.get("term") or c.get("concept") or "").strip()
        definition = str(c.get("definition") or "").strip()
        if term and definition:
            concepts.append({"term": term[:120], "definition": definition[:600],
                             "citations": _valid_cites(c.get("source_ids") or [], num_map)})
    if not concepts:
        concepts = fallback["key_concepts"]

    examples = norm_blocks(data.get("examples"), fallback["examples"])

    app_raw = data.get("applications")
    if isinstance(app_raw, dict):
        applications = _block(str(app_raw.get("text") or ""), _valid_cites(app_raw.get("source_ids") or [], num_map))
    elif isinstance(app_raw, str):
        applications = _block(app_raw, [])
    else:
        applications = fallback["applications"]
    if not applications.get("text"):
        applications = fallback["applications"]
    # Application prompts are always supplementary (they are not claims from the source).
    applications["supplementary"] = True

    takeaways = norm_blocks(data.get("takeaways"), fallback["takeaways"])

    practice = []
    for q in (data.get("practice") or data.get("quiz") or []):
        nq = _normalize_question(q, num_map)
        if nq:
            practice.append(nq)
    if len(practice) < 2:
        existing = {p["prompt"] for p in practice}
        for q in fallback["practice"]:
            if q["prompt"] not in existing:
                practice.append(q)
            if len(practice) >= 3:
                break
    practice = practice[:5]

    cards = []
    for c in (data.get("flashcards") or []):
        nc = _normalize_flashcard(c, num_map)
        if nc:
            cards.append(nc)
    if len(cards) < 2:
        existing = {c["front"] for c in cards}
        for c in fallback["flashcards"]:
            if c["front"] not in existing:
                cards.append(c)
            if len(cards) >= 3:
                break
    cards = cards[:6]

    action_raw = data.get("action")
    if isinstance(action_raw, dict) and str(action_raw.get("title") or "").strip():
        action = {"title": str(action_raw.get("title"))[:180], "description": str(action_raw.get("description") or "")[:900]}
    else:
        action = fallback["action"]

    notes = [str(n).strip() for n in (data.get("supplementary_notes") or []) if str(n).strip()]
    gaps = [str(g).strip() for g in (data.get("gaps") or []) if str(g).strip()]
    return {
        "version": 1, "introduction": intro, "objectives": objectives, "explanation": explanation,
        "key_concepts": concepts, "examples": examples, "applications": applications, "takeaways": takeaways,
        "practice": practice, "action": action, "flashcards": cards,
        "supplementary_notes": notes[:6], "gaps": gaps[:4],
    }


def build_local_lesson(title: str, refs: list[SourceRef], *, objective: str = "", index: int = 1, seed: int = 7) -> dict:
    """Deterministic, source-grounded lesson builder. Never claims to be LLM output."""
    refs = [r for r in refs if r.content.strip()]
    if not refs:
        refs = [SourceRef(label="Source", content="No readable source text was available for this lesson.")]
    all_text = "\n".join(r.content for r in refs)
    terms = top_terms(all_text, 8) or ["the key idea"]
    primary = terms[0]
    first_sentences = sentences(refs[0].content) or [clip(refs[0].content, 220)]
    first = refs[0]

    intro = _block(
        f"This lesson explores {title.lower()} through the ideas in your source material. "
        f"It starts from the source's own explanation of {primary} and then gives you a chance to check your understanding.",
        [citation_for(first, first_sentences[0])],
    )
    objectives = [
        f"Explain {primary} in your own words.",
        f"Describe how {', '.join(terms[1:3]) or 'the key ideas'} connect in the source.",
        "Apply one idea from this lesson to a realistic situation.",
    ]
    if objective.strip():
        objectives.insert(0, f"Work toward the course goal: {objective.strip()[:180]}")

    explanation = []
    for ref in refs[:4]:
        sents = sentences(ref.content)
        if not sents:
            sents = [clip(ref.content, 300)]
        for start in range(0, min(len(sents), 4), 2):
            body = " ".join(sents[start:start + 2])
            explanation.append(_block(body, [citation_for(ref, sents[start])]))

    key_concepts = []
    for term in terms[:4]:
        pattern = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)
        found: tuple[SourceRef, str] | None = None
        for ref in refs:
            for s in sentences(ref.content) or [clip(ref.content, 300)]:
                if pattern.search(s):
                    found = (ref, s)
                    break
            if found:
                break
        if found:
            key_concepts.append({"term": term, "definition": clip(found[1], 420),
                                 "citations": [citation_for(found[0], found[1])]})
    if not key_concepts:
        key_concepts = [{"term": primary, "definition": clip(first_sentences[0], 420),
                         "citations": [citation_for(first, first_sentences[0])]}]

    examples = []
    marker = re.compile(r"\b(for example|for instance|such as|e\.g\.|consider|suppose|imagine)\b", re.I)
    for ref in refs:
        for s in sentences(ref.content):
            if marker.search(s):
                examples.append(_block(s, [citation_for(ref, s)]))
                if len(examples) >= 2:
                    break
        if len(examples) >= 2:
            break
    if not examples:
        sents = sentences(first.content) or [clip(first.content, 260)]
        pick = sents[1] if len(sents) > 1 else sents[0]
        examples.append(_block(f"Worked example from the source: {pick}", [citation_for(first, pick)]))

    apps = _block(
        f"Application task: find one real situation around you where “{primary}” appears. "
        f"Describe the situation in three sentences, then name one decision it changes. "
        f"Compare your answer with the source section “{first.label}”.",
        [], supplementary=True,
    )
    takeaways = []
    for ref in refs[:3]:
        sents = sentences(ref.content) or [clip(ref.content, 260)]
        takeaways.append(_block(sents[0], [citation_for(ref, sents[0])]))

    practice = make_questions(refs, count=3, seed=seed + index)
    cards = make_flashcards(refs, count=3)
    action = {
        "title": f"Explain “{primary}” to someone else",
        "description": (f"Write 3–5 sentences that explain {primary} without looking at the lesson. "
                        "Then add one example from your own life or work and note what you had to check in the source."),
    }
    return {
        "version": 1, "introduction": intro, "objectives": objectives, "explanation": explanation,
        "key_concepts": key_concepts, "examples": examples, "applications": apps, "takeaways": takeaways,
        "practice": practice, "action": action, "flashcards": cards,
        "supplementary_notes": ["This lesson was assembled from source passages by the local extractive builder, not by a language model."],
        "gaps": [],
    }


def _titleize(terms: list[str], fallback: str) -> str:
    if not terms:
        return fallback
    return " & ".join(t[:1].upper() + t[1:] for t in terms[:2])


def make_local_plan(refs: list[SourceRef], chapter_count: int, lessons_per_chapter: int, objective: str = "") -> dict:
    chapter_count = max(1, min(8, int(chapter_count or 3)))
    lessons_per_chapter = max(1, min(3, int(lessons_per_chapter or 2)))
    refs = [r for r in refs if r.content.strip()]
    if not refs:
        return {"title": "Learning Course", "description": "", "overview": "", "objectives": [], "chapters": [
            {"title": "Introduction", "summary": "", "lessons": [{"title": "Start here", "summary": ""}]}]}
    chapters = []
    for ci in range(chapter_count):
        ch_refs = refs[ci::chapter_count]
        if not ch_refs:
            ch_refs = [refs[ci % len(refs)]]
        terms = top_terms("\n".join(r.content for r in ch_refs), 8)
        ch_title = _titleize(terms, f"Chapter {ci + 1}: {ch_refs[0].label}")
        n_lessons = min(lessons_per_chapter, len(ch_refs))
        lessons = []
        for li in range(n_lessons):
            l_refs = ch_refs[li::n_lessons]
            if not l_refs:
                l_refs = [ch_refs[li % len(ch_refs)]]
            l_terms = top_terms("\n".join(r.content for r in l_refs), 4) or terms[:2]
            focus = " & ".join(t for t in l_terms[:2]) or "Key ideas"
            l_title = f"{focus}: {['Core ideas', 'Going deeper', 'Putting it together'][li % 3]}"
            first_s = (sentences(l_refs[0].content) or [clip(l_refs[0].content, 200)])[0]
            lessons.append({"title": l_title, "summary": clip(first_s, 200), "source_labels": [r.label for r in l_refs]})
        first_chunk = sentences(ch_refs[0].content) or [clip(ch_refs[0].content, 200)]
        chapters.append({"title": ch_title, "summary": clip(first_chunk[0], 240), "lessons": lessons})
    all_terms = top_terms("\n".join(r.content for r in refs), 6)
    return {
        "title": _titleize(all_terms, "Learning Course"),
        "description": f"A source-grounded course built from {len(refs)} passages.",
        "overview": (f"This course turns your material into {chapter_count} chapters. "
                     f"It focuses on {', '.join(all_terms[:4]) or 'the central ideas'} and checks your understanding with practice questions."),
        "objectives": [f"Explain {t} in your own words." for t in all_terms[:3]] + ([f"Work toward: {objective}" ] if objective else []),
        "chapters": chapters,
    }


def _chunks_for_plan(refs: list[SourceRef], max_chars: int = 7000) -> str:
    blocks, total = [], 0
    step = max(1, len(refs) // 14)
    for i, ref in enumerate(refs[::step][:14], 1):
        block = f"[S{i}] {ref.label}\n{clip(ref.content, 900)}"
        if total + len(block) > max_chars:
            break
        blocks.append(block)
        total += len(block)
    return "\n\n".join(blocks)


def normalize_plan(data: dict, refs: list[SourceRef], chapter_count: int, lessons_per_chapter: int) -> dict:
    if not isinstance(data, dict):
        raise AIOutputError("Plan is not an object")
    chapters_raw = data.get("chapters")
    if not isinstance(chapters_raw, list) or not chapters_raw:
        raise AIOutputError("Plan has no chapters")
    chapters = []
    for ci, ch in enumerate(chapters_raw[:max(1, min(8, chapter_count))]):
        if not isinstance(ch, dict):
            continue
        title = str(ch.get("title") or f"Chapter {ci + 1}").strip()[:220]
        lessons_raw = ch.get("lessons") or ch.get("lesson_titles") or []
        lessons = []
        if isinstance(lessons_raw, list):
            for li, ls in enumerate(lessons_raw[:max(1, min(3, lessons_per_chapter))]):
                if isinstance(ls, str):
                    lessons.append({"title": ls.strip()[:220], "summary": ""})
                elif isinstance(ls, dict) and str(ls.get("title") or "").strip():
                    lessons.append({"title": str(ls["title"]).strip()[:220], "summary": str(ls.get("summary") or "")[:260]})
        if not lessons:
            lessons = [{"title": f"{title}: core ideas", "summary": ""}]
        chapters.append({"title": title, "summary": str(ch.get("summary") or "")[:400], "lessons": lessons})
    if not chapters:
        raise AIOutputError("Plan has no usable chapters")
    objectives = [str(o).strip() for o in (data.get("objectives") or []) if str(o).strip()][:6]
    return {
        "title": str(data.get("title") or "").strip()[:220],
        "description": str(data.get("description") or "").strip()[:900],
        "overview": str(data.get("overview") or "").strip()[:1400],
        "objectives": objectives,
        "chapters": chapters,
    }


def _persist_lesson(db, course: Course, chapter: Chapter | None, lesson: Lesson | None, title: str, summary: str,
                    content: dict, position: int, user_id: str, mode: str, language: str, note: str | None = None,
                    estimated_minutes: int = 10) -> Lesson:
    if lesson is None:
        lesson = Lesson(course_id=course.id, user_id=user_id)
        db.add(lesson)
    lesson.chapter_id = chapter.id if chapter else None
    lesson.title = title[:280]
    lesson.summary = (summary or "")[:500]
    lesson.content = content
    lesson.position = position
    lesson.estimated_minutes = estimated_minutes
    lesson.mode = mode
    lesson.language = language
    lesson.status = "ready"
    lesson.generation_note = note
    db.flush()
    db.execute(delete(LessonSource).where(LessonSource.lesson_id == lesson.id))
    db.execute(delete(PracticalAction).where(PracticalAction.lesson_id == lesson.id))
    seen = set()
    for cite in collect_citations(content):
        key = cite.get("chunk_id")
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        db.add(LessonSource(lesson_id=lesson.id, chunk_id=cite.get("chunk_id"), document_id=cite.get("document_id"),
                            label=cite.get("label", ""), quote=cite.get("quote", ""), locator=cite.get("locator") or {}))
    action = content.get("action") or {}
    if isinstance(action, dict) and action.get("title"):
        db.add(PracticalAction(lesson_id=lesson.id, course_id=course.id, user_id=user_id,
                               title=str(action.get("title"))[:280], description=str(action.get("description") or "")))
    return lesson


def collect_citations(content: dict) -> list[dict]:
    cites: list[dict] = []
    if not isinstance(content, dict):
        return cites

    def add_from(obj):
        if isinstance(obj, dict):
            for c in obj.get("citations") or []:
                if isinstance(c, dict) and (c.get("label") or c.get("quote")):
                    cites.append(c)

    add_from(content.get("introduction"))
    for key in ("explanation", "examples", "takeaways"):
        v = content.get(key)
        if isinstance(v, list):
            for b in v:
                add_from(b)
    for c in content.get("key_concepts") or []:
        add_from(c)
    add_from(content.get("applications"))
    return cites


def _question_payload(q: dict, position: int) -> dict:
    return {
        "position": position, "type": q["type"], "prompt": q["prompt"], "options": q.get("options") or [],
        "answer": q.get("answer") or {}, "explanation": q.get("explanation") or "", "concept": q.get("concept") or "",
        "source_chunk_id": q.get("source_chunk_id"), "source_label": q.get("source_label") or "",
        "source_quote": q.get("source_quote") or "",
    }


def _create_course_resources(db, course: Course, lessons: list[Lesson], user_id: str) -> None:
    """Create one course quiz and one deck from the lessons' practice and flashcards."""
    existing_quiz = db.scalar(select(Quiz).where(Quiz.course_id == course.id, Quiz.user_id == user_id))
    existing_deck = db.scalar(select(FlashcardDeck).where(FlashcardDeck.course_id == course.id, FlashcardDeck.user_id == user_id))
    questions, cards = [], []
    for lesson in lessons:
        content = lesson.content or {}
        for q in content.get("practice") or []:
            if len(questions) < 30:
                questions.append((lesson.id, q))
        for c in content.get("flashcards") or []:
            if len(cards) < 40:
                cards.append((lesson.id, c))
    if questions and not existing_quiz:
        quiz = Quiz(user_id=user_id, course_id=course.id, title=f"{course.title} — Knowledge check",
                    difficulty=course.difficulty, mode=course.mode)
        db.add(quiz)
        db.flush()
        for i, (_lesson_id, q) in enumerate(questions):
            nq = _normalize_question(q)
            if nq:
                db.add(QuizQuestion(quiz_id=quiz.id, **_question_payload(nq, i)))
    if cards and not existing_deck:
        deck = FlashcardDeck(user_id=user_id, course_id=course.id, title=f"{course.title} — Flashcards",
                            description="Auto-created from lesson key ideas. Uses spaced repetition.")
        db.add(deck)
        db.flush()
        for _lesson_id, c in cards:
            if not isinstance(c, dict) or not c.get("front") or not c.get("back"):
                continue
            card = Flashcard(deck_id=deck.id, user_id=user_id, front=c["front"], back=c["back"],
                             concept=c.get("concept") or "", source_chunk_id=c.get("source_chunk_id"),
                             source_label=c.get("source_label") or "", source_quote=c.get("source_quote") or "")
            db.add(card)
            db.flush()
            db.add(ReviewSchedule(flashcard_id=card.id, user_id=user_id))


async def _ai_plan(refs: list[SourceRef], req: dict) -> dict:
    lang = LANGUAGE_NAMES.get(req.get("language", "en"), "English")
    chapter_count = int(req.get("chapter_count", 3))
    lpc = int(req.get("lessons_per_chapter", 2))
    system = (
        "You are a careful curriculum designer for LearnSphere. Build courses ONLY from the supplied source excerpts. "
        "Do not invent facts. Return only valid JSON. Use the requested language for all learner-facing text. "
        "Keep important technical terms clear; you may add the original term in parentheses."
    )
    user = f"""Create a course plan.
Target language: {lang}
Learner objective: {req.get('objective') or 'Understand the source material deeply'}
Difficulty: {req.get('difficulty')}
Learning format: {req.get('learning_format')}
Number of chapters: {chapter_count}
Lessons per chapter: {lpc}

SOURCE EXCERPTS:
{_chunks_for_plan(refs)}

Return JSON exactly in this shape:
{{"title":"...","description":"...","overview":"...","objectives":["..."],"chapters":[{{"title":"...","summary":"...","lessons":[{{"title":"...","summary":"..."}}]}}]}}"""
    data = await require_json([{"role": "system", "content": system}, {"role": "user", "content": user}], temperature=0.2)
    return normalize_plan(data, refs, chapter_count, lpc)


async def require_json(messages: list[dict], temperature: float = 0.2, retries: int = 1):
    from .ai import require_json as _require_json
    return await _require_json(messages, temperature=temperature, retries=retries)


async def _ai_lesson_content(title: str, summary: str, refs: list[SourceRef], req: dict) -> dict:
    lang = LANGUAGE_NAMES.get(req.get("language", "en"), "English")
    num_map = {i + 1: r for i, r in enumerate(refs)}
    blocks = "\n\n".join(f"[S{i + 1}] {r.label}\n{clip(r.content, 1900)}" for i, r in enumerate(refs))
    fallback = build_local_lesson(title, refs, objective=req.get("objective") or "", seed=11)
    system = (
        "You are LearnSphere's lesson writer. Every factual claim in explanation, examples, key concepts and takeaways "
        "MUST be supported by the numbered source excerpts and cite them with source_ids. Never invent citations. "
        "If the excerpts do not cover something, say so in gaps instead of guessing. Put general knowledge or advice "
        "only in applications or supplementary_notes. Return only valid JSON."
    )
    user = f"""Write one complete lesson as JSON.
Lesson title: {title}
Lesson summary: {summary}
Course objective: {req.get('objective') or 'Understand the material'}
Difficulty: {req.get('difficulty')}
Explanation depth: {req.get('explanation_depth')}
Lesson duration target: {req.get('lesson_duration')} minutes
Target language: {lang}
Learning format preference: {req.get('learning_format')}

VALID SOURCE IDS: 1..{len(refs)}. Only use these integers in source_ids.

SOURCES:
{blocks}

Return JSON exactly in this shape:
{{"introduction":{{"text":"...","source_ids":[1]}},
"objectives":["..."],
"explanation":[{{"text":"one or two clear paragraphs","source_ids":[1]}}],
"key_concepts":[{{"term":"...","definition":"...","source_ids":[1]}}],
"examples":[{{"text":"...","source_ids":[1]}}],
"applications":{{"text":"practical application task for the learner","source_ids":[1]}},
"takeaways":[{{"text":"...","source_ids":[1]}}],
"practice":[
 {{"type":"mcq","prompt":"...","options":["A","B","C","D"],"answer_index":0,"explanation":"...","concept":"...","source_ids":[1]}},
 {{"type":"true_false","prompt":"...","answer":true,"explanation":"...","concept":"...","source_ids":[1]}},
 {{"type":"fill_blank","prompt":"... _____ ...","answer":"word","explanation":"...","concept":"...","source_ids":[1]}},
 {{"type":"short_answer","prompt":"...","answer":"reference answer","keywords":["key","ideas"],"explanation":"...","concept":"...","source_ids":[1]}}
],
"action":{{"title":"short practical action","description":"what to do and reflect on"}},
"flashcards":[{{"front":"question","back":"answer from source","concept":"...","source_ids":[1]}}],
"gaps":["anything the sources do not cover"],
"supplementary_notes":["any general advice not from the source"]}}

Make 3-5 practice questions including at least one conceptual or application question and 3-5 flashcards. Use {lang}."""
    data = await require_json([{"role": "system", "content": system}, {"role": "user", "content": user}], temperature=0.25)
    content = normalize_ai_lesson_content(data, num_map, refs, fallback)
    if not list(num_map.keys()):
        content["supplementary_notes"].append("No source excerpts were found for this lesson.")
    return content


async def generate_lesson_content(title: str, summary: str, refs: list[SourceRef], req: dict) -> tuple[dict, bool, str | None]:
    """Try AI (per caller policy), else local. Returns content, used_ai, note."""
    prefer = req.get("mode") or "auto"
    if prefer != "extractive":
        status = await ai_status()
        if status["reachable"] and status["model_available"]:
            try:
                content = await _ai_lesson_content(title, summary, refs, req)
                return content, True, None
            except (AIUnavailable, AIOutputError) as exc:
                logger.warning("AI lesson generation failed, falling back: %s", exc)
                if prefer == "ollama":
                    raise AIUnavailable(f"Ollama lesson generation failed: {exc}") from exc
        elif prefer == "ollama":
            raise AIUnavailable(status["message"])
    return build_local_lesson(title, refs, objective=req.get("objective") or "", seed=13), False, (
        "Built with the local extractive builder because no LLM was used for this lesson.")


async def generate_course_job(course_id: str, user_id: str, req: dict) -> None:
    db = SessionLocal()
    try:
        course = db.get(Course, course_id)
        if not course:
            return
        doc_ids = req.get("document_ids") or ([course.document_id] if course.document_id else [])
        chunks = db.scalars(
            select(DocumentChunk).where(DocumentChunk.user_id == user_id, DocumentChunk.document_id.in_(doc_ids))
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        ).all() if doc_ids else []
        refs = [to_ref(c) for c in chunks]
        if not refs:
            course.status = "failed"
            course.generation_error = "No processed source text was found. Import and process a document first."
            course.progress = 100
            db.commit()
            return

        prefer = req.get("mode") or "auto"
        status = await ai_status()
        ai_ready = bool(status["reachable"] and status["model_available"])
        if prefer == "ollama" and not ai_ready:
            course.status = "failed"
            course.generation_error = status["message"]
            course.progress = 100
            db.commit()
            return
        use_ai = prefer in ("auto", "ollama") and ai_ready
        course.generation_note = None
        course.generation_error = None
        course.progress = 8
        db.commit()

        chapter_count = int(req.get("chapter_count") or 3)
        lpc = int(req.get("lessons_per_chapter") or 2)
        plan = None
        plan_ai = False
        if use_ai:
            try:
                plan = await _ai_plan(refs, req)
                plan_ai = True
            except (AIUnavailable, AIOutputError) as exc:
                logger.warning("AI plan failed: %s", exc)
                if prefer == "ollama":
                    course.status = "failed"
                    course.generation_error = f"Ollama course planning failed: {exc}"
                    course.progress = 100
                    db.commit()
                    return
        if plan is None:
            plan = make_local_plan(refs, chapter_count, lpc, req.get("objective") or "")
        # Update the course header
        if req.get("title"):
            course.title = req["title"][:280]
        elif plan.get("title"):
            course.title = plan["title"][:280]
        if req.get("objective"):
            course.objective = req["objective"][:1000]
        course.description = plan.get("description") or course.description or ""
        course.overview = plan.get("overview") or course.overview or ""
        course.objectives = plan.get("objectives") or course.objectives or []
        course.progress = 22
        db.commit()

        # Reset chapters. The initial job has none; this also makes retrying a failed job safe.
        for old in db.scalars(select(Chapter).where(Chapter.course_id == course.id)).all():
            db.delete(old)
        existing_lessons = db.scalars(select(Lesson).where(Lesson.course_id == course.id).order_by(Lesson.position)).all()
        db.flush()

        total_lessons = max(1, sum(len(ch["lessons"]) for ch in plan["chapters"]))
        done = 0
        lesson_list: list[Lesson] = []
        ai_lessons = 0
        local_lessons = 0
        lesson_pos = 0
        for ci, ch_plan in enumerate(plan["chapters"]):
            chapter = Chapter(course_id=course.id, title=ch_plan["title"][:280], summary=ch_plan.get("summary") or "", position=ci)
            db.add(chapter)
            db.flush()
            for li, ls_plan in enumerate(ch_plan["lessons"]):
                # choose evidence for this lesson
                q = f"{ls_plan['title']} {ls_plan.get('summary') or ''} {req.get('objective') or ''}"
                picked_refs: list[SourceRef] = []
                if req.get("mode") != "extractive":
                    # retrieve inside the already loaded refs using a local, dependency-free rank
                    from .rag import lexical_score, local_embedding, cosine
                    qv = local_embedding(q)
                    ranked = sorted(refs, key=lambda r: -(
                        0.55 * max(0.0, cosine(qv, local_embedding(r.content))) +
                        0.45 * min(1.0, lexical_score(q, r.content) / 2.0)))
                    picked_refs = ranked[:4]
                else:
                    picked_refs = refs[(lesson_pos * 2) % len(refs): (lesson_pos * 2) % len(refs) + 3] or refs[:3]
                if not picked_refs:
                    picked_refs = refs[:3]
                content = None
                used_ai = False
                note = None
                if use_ai:
                    try:
                        content, used_ai, note = await generate_lesson_content(ls_plan["title"], ls_plan.get("summary") or "", picked_refs,
                                                                              {**req, "mode": "ollama" if prefer == "ollama" else "auto"})
                    except AIUnavailable as exc:
                        if prefer == "ollama":
                            raise
                        content = None
                        note = str(exc)
                if content is None:
                    fallback_refs = refs[(lesson_pos * 2) % len(refs): (lesson_pos * 2) % len(refs) + 3] or refs[:3]
                    content = build_local_lesson(ls_plan["title"], fallback_refs, objective=req.get("objective") or "", seed=17 + lesson_pos)
                    used_ai = False
                    note = "Built with the local extractive builder because AI generation was unavailable for this lesson."
                if used_ai:
                    ai_lessons += 1
                    if not note:
                        note = f"AI-generated with Ollama ({settings.ollama_model}) and checked against {len(picked_refs)} source passages."
                else:
                    local_lessons += 1
                old_lesson = existing_lessons[lesson_pos] if lesson_pos < len(existing_lessons) else None
                lesson = _persist_lesson(db, course, chapter, old_lesson, ls_plan["title"], ls_plan.get("summary") or "",
                                         content, lesson_pos, user_id, "ai" if used_ai else "extractive",
                                         req.get("language") or "en", note, int(req.get("lesson_duration") or 10))
                lesson_list.append(lesson)
                lesson_pos += 1
                done += 1
                course.progress = 25 + int(65 * done / total_lessons)
                db.commit()

        # remove leftover lessons from a previous longer run and recreate resources
        for stale in existing_lessons[lesson_pos:]:
            db.delete(stale)
        db.flush()
        if not use_ai:
            course.mode = "extractive"
            course.generation_note = ("Built with LearnSphere's local extractive builder (no LLM used). "
                                      "Every explanation, question and flashcard is tied to a source passage."
                                      if prefer != "ollama" else "Built locally.")
        elif ai_lessons == 0:
            course.mode = "extractive"
            course.generation_note = "Ollama was reachable but every AI lesson failed, so the local extractive builder was used."
        elif local_lessons > 0:
            course.mode = "hybrid"
            course.generation_note = (f"Mixed mode: {ai_lessons} lesson(s) generated with Ollama ({settings.ollama_model}) and "
                                      f"{local_lessons} built with the local extractive builder because AI failed for those lessons.")
        else:
            course.mode = "ai"
            course.generation_note = (f"All lessons generated with Ollama ({settings.ollama_model}) in a {len(plan['chapters'])}-step plan. "
                                      "Every citation was checked against an actual source chunk.")
        course.estimated_minutes = total_lessons * int(req.get("lesson_duration") or 10)
        _create_course_resources(db, course, lesson_list, user_id)
        course.status = "draft"
        course.progress = 100
        db.commit()
    except Exception as exc:
        logger.exception("Course generation failed for %s", course_id)
        db.rollback()
        course = db.get(Course, course_id)
        if course:
            course.status = "failed"
            course.generation_error = str(exc)[:2000]
            course.progress = 100
            db.commit()
    finally:
        db.close()


def course_doc_ids(course: Course) -> list[str]:
    ids = list(course.document_ids or [])
    if course.document_id and course.document_id not in ids:
        ids.insert(0, course.document_id)
    return ids


async def regenerate_lesson(db, user, lesson: Lesson, instructions: str = "", mode: str = "auto") -> Lesson:
    course = db.get(Course, lesson.course_id)
    if not course or course.user_id != user.id:
        raise PermissionError("Lesson not found")
    doc_ids = course_doc_ids(course)
    refs = [to_ref(c) for c in db.scalars(
        select(DocumentChunk).where(DocumentChunk.user_id == user.id, DocumentChunk.document_id.in_(doc_ids))
        .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)).all()] if doc_ids else []
    if not refs:
        raise ValueError("This course has no source chunks to regenerate from.")
    from .rag import lexical_score, local_embedding, cosine
    q = f"{lesson.title} {lesson.summary} {instructions}"
    qv = local_embedding(q)
    ranked = sorted(refs, key=lambda r: -(0.55 * max(0.0, cosine(qv, local_embedding(r.content))) +
                                          0.45 * min(1.0, lexical_score(q, r.content) / 2.0)))
    picked = ranked[:5]
    req = {"mode": mode, "language": lesson.language or course.language or "en", "difficulty": course.difficulty,
           "objective": (course.objective or "") + (" " + instructions if instructions else ""),
           "explanation_depth": course.explanation_depth, "lesson_duration": lesson.estimated_minutes,
           "learning_format": course.learning_format}
    content, used_ai, note = await generate_lesson_content(lesson.title, lesson.summary, picked, req)
    if used_ai:
        note = f"Regenerated with Ollama ({settings.ollama_model})" + (f" using your instruction: {instructions[:180]}" if instructions else ".")
    chapter = db.get(Chapter, lesson.chapter_id) if lesson.chapter_id else None
    _persist_lesson(db, course, chapter, lesson, lesson.title, lesson.summary, content, lesson.position, user.id,
                    "ai" if used_ai else "extractive", lesson.language, note, lesson.estimated_minutes)
    db.commit()
    db.refresh(lesson)
    return lesson


async def translate_lesson(db, user, lesson: Lesson, language: str) -> Lesson:
    course = db.get(Course, lesson.course_id)
    if not course or course.user_id != user.id:
        raise PermissionError("Lesson not found")
    status = await ai_status()
    if not (status["reachable"] and status["model_available"]):
        raise AIUnavailable("Translation needs a running language model. " + status["message"])
    lang = LANGUAGE_NAMES.get(language, language)
    content = {k: v for k, v in (lesson.content or {}).items() if k not in ("version",)}
    system = ("You translate learning content. Return valid JSON with exactly the same structure and keys. "
              "Translate all learner-facing text into the target language. Keep source quotes, citations, URLs and "
              "labels unchanged. Preserve important technical terms accurately: put the translated term first and the "
              "original English technical term in parentheses, e.g. “gradient descent (gradient descent)”. "
              "Do not add facts or change quiz answers' meaning. Keep answer_index and keywords structure identical.")
    user = f"Target language: {lang}\nTranslate this lesson JSON:\n{__import__('json').dumps(content, ensure_ascii=False)}"
    raw = await ollama_chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                            json_mode=True, temperature=0.15)
    try:
        data = parse_json_output(raw)
    except AIOutputError as exc:
        raise AIOutputError("The model did not return valid translated JSON.") from exc
    if not isinstance(data, dict) or "explanation" not in data:
        raise AIOutputError("Translation output was incomplete.")
    # Keep source evidence unchanged and rebuild the known keys.
    fallback = lesson.content or {}
    num_map = {}
    merged = {}
    for k in ("introduction", "objectives", "explanation", "key_concepts", "examples", "applications",
              "takeaways", "practice", "action", "flashcards", "supplementary_notes", "gaps"):
        if k in data and k in fallback:
            if k in ("introduction", "applications", "action", "objectives", "supplementary_notes", "gaps"):
                merged[k] = data[k]
            elif k in ("explanation", "examples", "takeaways"):
                # text translated; rest merge from translated blocks, citations stay original
                src_blocks = fallback.get(k) or []
                out = []
                if isinstance(data[k], list):
                    for i, b in enumerate(data[k]):
                        if isinstance(b, dict) and src_blocks and i < len(src_blocks):
                            nb = dict(src_blocks[i])
                            nb["text"] = str(b.get("text") or nb.get("text") or "")
                            out.append(nb)
                merged[k] = out or src_blocks
            elif k in ("key_concepts", "flashcards"):
                src_items = fallback.get(k) or []
                out = []
                if isinstance(data[k], list):
                    for i, b in enumerate(data[k]):
                        if isinstance(b, dict) and i < len(src_items):
                            nb = dict(src_items[i])
                            for key in ("term", "definition", "front", "back", "concept"):
                                if key in b and key in nb:
                                    nb[key] = str(b[key])
                            out.append(nb)
                merged[k] = out or src_items
            elif k == "practice":
                src_qs = fallback.get("practice") or []
                out = []
                if isinstance(data[k], list):
                    for i, b in enumerate(data[k]):
                        if isinstance(b, dict) and i < len(src_qs):
                            nq = dict(src_qs[i])
                            for key in ("prompt", "explanation", "options", "answer"):
                                if key in b:
                                    # keep original answer structure (indices stay stable); translate prompt/explanation/options
                                    if key == "answer":
                                        if isinstance(nq.get("answer"), dict) and "reference" in nq["answer"] and isinstance(b.get("answer"), dict):
                                            na = dict(nq["answer"])
                                            if b["answer"].get("reference"):
                                                na["reference"] = str(b["answer"]["reference"])
                                            nq["answer"] = na
                                    elif key == "options" and isinstance(b["options"], list) and len(b["options"]) == len(nq.get("options") or []):
                                        # options order is preserved by instruction; ensure the original answer text stays consistent
                                        nq["options"] = [str(o) for o in b["options"]]
                                    elif key in ("prompt", "explanation"):
                                        nq[key] = str(b[key])
                            out.append(nq)
                merged[k] = out or src_qs
    merged["version"] = 1
    merged["translated_from"] = lesson.language
    merged["translation_language"] = language
    lesson.content = merged
    lesson.language = language
    lesson.generation_note = (f"Translated into {lang} with Ollama ({settings.ollama_model}). Source quotes stay in the original language; "
                              "technical terms keep the original term in parentheses.")
    db.commit()
    db.refresh(lesson)
    return lesson
