from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import can_access_quiz, get_current_user
from ..models import Course, Document, Lesson, Quiz, QuizAttempt, QuizQuestion, User
from ..schemas import QuizCheckBody, QuizGenerateBody, QuizRetryBody, QuizSubmitBody
from ..serializers import attempt_out, quiz_brief, quiz_out
from ..services.activity import log_activity
from ..services.ai import AIOutputError, AIUnavailable
from ..services.courses import _question_payload
from ..services.quizzes import ALL_TYPES, build_questions, check_question, create_quiz, gather_chunks, grade_quiz

router = APIRouter(prefix="/quizzes", tags=["quizzes"])


@router.post("/generate", status_code=201)
async def generate_quiz(body: QuizGenerateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not (body.course_id or body.lesson_id or body.document_id):
        raise HTTPException(status_code=422, detail="Choose a course, lesson or document for the quiz.")
    if body.mode not in ("auto", "ollama", "extractive"):
        raise HTTPException(status_code=422, detail="Mode must be auto, ollama or extractive.")
    if body.types:
        bad = [t for t in body.types if t not in ALL_TYPES]
        if bad:
            raise HTTPException(status_code=422, detail="Unknown question type: " + ", ".join(bad))
    chunks = gather_chunks(db, user.id, course_id=body.course_id, lesson_id=body.lesson_id, document_id=body.document_id)
    if not chunks:
        raise HTTPException(status_code=409, detail="No processed source text was found for this quiz. Import or process a document first.")
    title = (body.title or "").strip()
    if not title:
        if body.lesson_id:
            l = db.get(Lesson, body.lesson_id)
            title = f"{l.title if l else 'Lesson'} — Quiz"
        elif body.course_id:
            c = db.get(Course, body.course_id)
            title = f"{c.title if c else 'Course'} — Quiz"
        else:
            d = db.get(Document, body.document_id)
            title = f"{d.title if d else 'Document'} — Quiz"
    try:
        qs, mode, _note = await build_questions(db, user, chunks, count=body.count, difficulty=body.difficulty,
                                                types=body.types, prefer=body.mode)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not qs:
        raise HTTPException(status_code=409, detail="Not enough readable sentences to build questions. Import a richer text.")
    quiz = create_quiz(db, user, qs, title=title, count=body.count, difficulty=body.difficulty, types=body.types,
                       course_id=body.course_id, lesson_id=body.lesson_id, document_id=body.document_id, mode=mode)
    db.commit()
    db.refresh(quiz)
    return quiz_out(db, quiz)


@router.get("")
def list_quizzes(course_id: str | None = None, document_id: str | None = None, lesson_id: str | None = None,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Quiz).where(Quiz.user_id == user.id)
    if course_id:
        stmt = stmt.where(Quiz.course_id == course_id)
    if document_id:
        stmt = stmt.where(Quiz.document_id == document_id)
    if lesson_id:
        stmt = stmt.where(Quiz.lesson_id == lesson_id)
    rows = db.scalars(stmt.order_by(Quiz.created_at.desc()).limit(100)).all()
    return {"quizzes": [quiz_brief(db, q) for q in rows]}


@router.get("/{quiz_id}")
def get_quiz(quiz_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.get(Quiz, quiz_id)
    if not quiz or not can_access_quiz(db, quiz, user):
        raise HTTPException(status_code=404, detail="Quiz not found.")
    data = quiz_out(db, quiz)
    data["is_owner"] = quiz.user_id == user.id
    return data


@router.post("/{quiz_id}/check")
def check_answer(quiz_id: str, body: QuizCheckBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.get(Quiz, quiz_id)
    if not quiz or not can_access_quiz(db, quiz, user):
        raise HTTPException(status_code=404, detail="Quiz not found.")
    q = db.get(QuizQuestion, body.question_id)
    if not q or q.quiz_id != quiz.id:
        raise HTTPException(status_code=404, detail="Question not found in this quiz.")
    return check_question(q, body.answer)


@router.post("/{quiz_id}/submit")
def submit_quiz(quiz_id: str, body: QuizSubmitBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.get(Quiz, quiz_id)
    if not quiz or not can_access_quiz(db, quiz, user):
        raise HTTPException(status_code=404, detail="Quiz not found.")
    questions = sorted(quiz.questions, key=lambda q: q.position)
    result = grade_quiz(questions, body.answers)
    attempt = QuizAttempt(quiz_id=quiz.id, user_id=user.id, answers=body.answers, score=result["score"],
                          max_score=result["max_score"], correct_count=result["correct_count"], total=result["total"],
                          weak_concepts=result["weak_concepts"], duration_seconds=body.duration_seconds)
    db.add(attempt)
    db.flush()
    log_activity(db, user.id, "quiz", max(0.5, min(60.0, body.duration_seconds / 60.0)), ref_id=quiz.id)
    db.commit()
    db.refresh(attempt)
    return {"attempt": attempt_out(attempt), "details": result["details"], "weak_concepts": result["weak_concepts"],
            "correct_count": result["correct_count"], "total": result["total"]}


@router.post("/{quiz_id}/retry", status_code=201)
def retry_quiz(quiz_id: str, body: QuizRetryBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.get(Quiz, quiz_id)
    if not quiz or not can_access_quiz(db, quiz, user):
        raise HTTPException(status_code=404, detail="Quiz not found.")
    questions = sorted(quiz.questions, key=lambda q: q.position)
    ids = body.question_ids
    if not ids:
        last = db.scalar(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == user.id)
                         .order_by(QuizAttempt.created_at.desc()).limit(1))
        if not last:
            raise HTTPException(status_code=400, detail="Take the quiz first, or send the question ids to retry.")
        # Find incorrect questions by regrading the last attempt.
        graded = grade_quiz(questions, last.answers or {})
        ids = [d["question_id"] for d in graded["details"] if not d["correct"]]
    wanted = [q for q in questions if q.id in set(ids)]
    if not wanted:
        raise HTTPException(status_code=400, detail="There are no incorrect questions to retry.")
    new_quiz = Quiz(user_id=user.id, course_id=quiz.course_id, lesson_id=quiz.lesson_id, document_id=quiz.document_id,
                    title=(quiz.title + " — Retry")[:280], difficulty=quiz.difficulty, mode=quiz.mode)
    db.add(new_quiz)
    db.flush()
    for i, q in enumerate(wanted):
        db.add(QuizQuestion(quiz_id=new_quiz.id, position=i, type=q.type, prompt=q.prompt, options=q.options, answer=q.answer,
                            explanation=q.explanation, concept=q.concept, source_chunk_id=q.source_chunk_id,
                            source_label=q.source_label, source_quote=q.source_quote))
    db.commit()
    db.refresh(new_quiz)
    return quiz_out(db, new_quiz)


@router.delete("/{quiz_id}")
def delete_quiz(quiz_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    quiz = db.get(Quiz, quiz_id)
    if not quiz or quiz.user_id != user.id:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    db.delete(quiz)
    db.commit()
    return {"ok": True}
