import copy
import json
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import can_view_course, get_optional_user, get_current_user
from ..models import (
    ActionCompletion, AudioAsset, Bookmark, Chapter, Course, Document, FlashcardDeck, LearningProgress, Lesson,
    LessonSource, PersonalNote, PracticalAction, Quiz, User,
)
from ..schemas import (
    ChapterCreateBody, ChapterUpdateBody, CourseGenerateBody, CourseUpdateBody, LessonUpdateBody, RegenerateBody,
    TranslateBody,
)
from ..serializers import course_brief, course_detail, lesson_out, note_out
from ..services.ai import AIOutputError, AIUnavailable
from ..services.courses import (
    _create_course_resources, _persist_lesson, build_local_lesson, course_doc_ids, generate_course_job,
    regenerate_lesson, translate_lesson,
)
from ..services.rag import local_embedding, lexical_score, cosine

router = APIRouter(tags=["courses"])
LANGS = {"en", "ta", "hi", "de"}
DIFFICULTIES = {"beginner", "intermediate", "advanced"}
MODES = {"auto", "ollama", "extractive"}


def _strip_chunk_ids(obj):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "chunk_id":
                out[k] = None
            elif k in ("document_id", "source_chunk_id"):
                out[k] = None
            else:
                out[k] = _strip_chunk_ids(v)
        return out
    if isinstance(obj, list):
        return [_strip_chunk_ids(v) for v in obj]
    return obj


@router.post("/courses/generate", status_code=202)
def generate_course(body: CourseGenerateBody, background: BackgroundTasks, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if body.difficulty not in DIFFICULTIES:
        raise HTTPException(status_code=422, detail="Difficulty must be beginner, intermediate or advanced.")
    if body.language not in LANGS:
        raise HTTPException(status_code=422, detail="Unsupported language.")
    if body.mode not in MODES:
        raise HTTPException(status_code=422, detail="Mode must be auto, ollama or extractive.")
    if body.learning_format not in ("interactive", "reading", "listening", "mixed"):
        raise HTTPException(status_code=422, detail="Unknown learning format.")
    if body.explanation_depth not in ("concise", "balanced", "deep"):
        raise HTTPException(status_code=422, detail="Unknown explanation depth.")
    ids = list(dict.fromkeys(body.document_ids))
    docs = db.scalars(select(Document).where(Document.id.in_(ids), Document.user_id == user.id)).all()
    if len(docs) != len(ids):
        raise HTTPException(status_code=404, detail="One or more source documents were not found.")
    not_ready = [d.title for d in docs if d.status != "ready"]
    if not_ready:
        raise HTTPException(status_code=409, detail="These documents are not ready yet: " + ", ".join(not_ready[:3]))
    course = Course(
        user_id=user.id, document_id=ids[0], document_ids=ids, title=(body.title.strip() or f"{docs[0].title} — Learning Course")[:280],
        description="", objective=body.objective.strip(), difficulty=body.difficulty, language=body.language,
        lesson_duration=body.lesson_duration, chapter_count=body.chapter_count, learning_format=body.learning_format,
        explanation_depth=body.explanation_depth, status="generating", progress=3, mode="extractive",
        generation_note="Generation is running.", estimated_minutes=body.lesson_duration * body.chapter_count * body.lessons_per_chapter,
        objectives=[], category="Imported material",
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    req = body.model_dump()
    req["mode"] = body.mode
    background.add_task(generate_course_job, course.id, user.id, req)
    return course_brief(db, course, user.id)


@router.get("/courses")
def list_courses(scope: str = "library", q: str | None = None, status: str | None = None, limit: int = 100,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if scope == "discover":
        stmt = select(Course).where(or_(Course.is_curated == True,  # noqa: E712
                                        (Course.is_public == True) & (Course.status == "published")))  # noqa: E712
    else:
        stmt = select(Course).where(Course.user_id == user.id)
        if status:
            stmt = stmt.where(Course.status == status)
    if q and q.strip():
        like = f"%{q.strip()[:100]}%"
        stmt = stmt.where(or_(Course.title.ilike(like), Course.description.ilike(like), Course.category.ilike(like)))
    courses = db.scalars(stmt.order_by(Course.updated_at.desc()).limit(max(1, min(200, limit)))).all()
    return {"courses": [course_brief(db, c, user.id, for_discover=(scope == "discover")) for c in courses], "total": len(courses)}


@router.post("/courses/{course_id}/save")
def save_course(course_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    origin = db.get(Course, course_id)
    if not origin or not (origin.is_curated or (origin.is_public and origin.status == "published")):
        raise HTTPException(status_code=404, detail="This course is not available in Discover.")
    existing = db.scalar(select(Course).where(Course.user_id == user.id, Course.origin_course_id == origin.id))
    if existing:
        return course_brief(db, existing, user.id)
    new_course = Course(
        user_id=user.id, document_id=None, document_ids=[], origin_course_id=origin.id, title=origin.title,
        description=origin.description, overview=origin.overview, objective=origin.objective, difficulty=origin.difficulty,
        language=origin.language, lesson_duration=origin.lesson_duration, chapter_count=len(origin.chapters),
        learning_format=origin.learning_format, explanation_depth=origin.explanation_depth, status="published", progress=100,
        mode=origin.mode, generation_note=origin.generation_note, is_public=False, is_curated=False,
        cover_color=origin.cover_color, emoji=origin.emoji, category=origin.category, tags=list(origin.tags or []),
        objectives=list(origin.objectives or []), estimated_minutes=origin.estimated_minutes,
    )
    db.add(new_course)
    db.flush()
    chapter_map: dict[str, Chapter] = {}
    for ch in sorted(origin.chapters, key=lambda c: c.position):
        nch = Chapter(course_id=new_course.id, title=ch.title, summary=ch.summary, position=ch.position)
        db.add(nch)
        db.flush()
        chapter_map[ch.id] = nch
    new_lessons = []
    for l in sorted(origin.lessons, key=lambda x: x.position):
        content = _strip_chunk_ids(copy.deepcopy(l.content or {}))
        lesson = _persist_lesson(db, new_course, chapter_map.get(l.chapter_id), None, l.title, l.summary, content,
                                 l.position, user.id, "curated" if origin.is_curated else origin.mode, l.language,
                                 (f"Saved from {'LearnSphere Discover' if origin.is_curated else 'a shared public course'}. "
                                  + (l.generation_note or "")), l.estimated_minutes)
        new_lessons.append(lesson)
    _create_course_resources(db, new_course, new_lessons, user.id)
    db.commit()
    db.refresh(new_course)
    return course_brief(db, new_course, user.id)


@router.get("/courses/{course_id}")
def get_course(course_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.get(Course, course_id)
    if not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Course not found.")
    data = course_detail(db, course, user.id, can_edit=(course.user_id == user.id))
    if course.user_id != user.id:
        data["shared_access"] = True
    # Source documents for tutor scope (owned courses only)
    if course.user_id == user.id:
        doc_ids = course_doc_ids(course)
        docs = db.scalars(select(Document).where(Document.id.in_(doc_ids), Document.user_id == user.id)).all() if doc_ids else []
        data["documents"] = [{"id": d.id, "title": d.title, "file_type": d.file_type, "status": d.status} for d in docs]
    return data


@router.patch("/courses/{course_id}")
def update_course(course_id: str, body: CourseUpdateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found.")
    data = body.model_dump(exclude_unset=True)
    if "status" in data:
        if data["status"] not in ("draft", "published"):
            raise HTTPException(status_code=422, detail="Status can only be draft or published.")
        if course.status in ("generating", "failed") and data["status"] == "published":
            raise HTTPException(status_code=409, detail="Finish generation before publishing.")
        course.status = data["status"]
    if "is_public" in data:
        if data["is_public"] and (course.status != "published"):
            raise HTTPException(status_code=422, detail="Publish the course before listing it publicly in Discover.")
        course.is_public = bool(data["is_public"])
    if "difficulty" in data and data["difficulty"] not in DIFFICULTIES:
        raise HTTPException(status_code=422, detail="Unknown difficulty.")
    if "language" in data and data["language"] not in LANGS:
        raise HTTPException(status_code=422, detail="Unsupported language.")
    for field in ("title", "description", "overview", "objective", "objectives", "difficulty", "language", "emoji",
                  "category", "tags", "learning_format", "explanation_depth"):
        if field in data and data[field] is not None:
            value = data[field]
            if isinstance(value, str):
                value = value.strip()
            if field == "title" and not value:
                raise HTTPException(status_code=422, detail="Title cannot be empty.")
            setattr(course, field, value)
    course.updated_at = datetime.utcnow()
    db.commit()
    return course_brief(db, course, user.id)


@router.delete("/courses/{course_id}")
def delete_course(course_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found.")
    db.delete(course)
    db.commit()
    return {"ok": True}


@router.post("/courses/{course_id}/chapters", status_code=201)
def add_chapter(course_id: str, body: ChapterCreateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course = db.get(Course, course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Course not found.")
    pos = max([c.position for c in course.chapters] or [-1]) + 1
    ch = Chapter(course_id=course.id, title=body.title.strip()[:280], summary=body.summary.strip(), position=pos)
    db.add(ch)
    course.chapter_count = len(course.chapters) + 1
    db.commit()
    return {"id": ch.id, "title": ch.title, "summary": ch.summary, "position": ch.position, "lessons": []}


@router.patch("/chapters/{chapter_id}")
def update_chapter(chapter_id: str, body: ChapterUpdateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ch = db.get(Chapter, chapter_id)
    course = db.get(Course, ch.course_id) if ch else None
    if not ch or not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Chapter not found.")
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(status_code=422, detail="Chapter title cannot be empty.")
        ch.title = body.title.strip()[:280]
    if body.summary is not None:
        ch.summary = body.summary.strip()
    if body.position is not None:
        ch.position = body.position
    db.commit()
    return {"id": ch.id, "title": ch.title, "summary": ch.summary, "position": ch.position}


@router.delete("/chapters/{chapter_id}")
def delete_chapter(chapter_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ch = db.get(Chapter, chapter_id)
    course = db.get(Course, ch.course_id) if ch else None
    if not ch or not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Chapter not found.")
    for l in db.scalars(select(Lesson).where(Lesson.chapter_id == ch.id)).all():
        l.chapter_id = None
    db.delete(ch)
    db.flush()
    course.chapter_count = len(db.scalars(select(Chapter).where(Chapter.course_id == course.id)).all())
    db.commit()
    return {"ok": True}


def _lesson_for_edit(db, lesson_id: str, user: User) -> tuple[Lesson, Course]:
    lesson = db.get(Lesson, lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="Lesson not found.")
    return lesson, course


@router.get("/lessons/{lesson_id}")
def get_lesson(lesson_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.get(Lesson, lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    data = lesson_out(db, lesson, user.id)
    data["course"] = course_brief(db, course, user.id)
    data["can_edit"] = course.user_id == user.id
    ordered = sorted(course.lessons, key=lambda l: l.position)
    idx = next((i for i, l in enumerate(ordered) if l.id == lesson.id), -1)
    data["prev_lesson"] = {"id": ordered[idx - 1].id, "title": ordered[idx - 1].title} if idx > 0 else None
    data["next_lesson"] = {"id": ordered[idx + 1].id, "title": ordered[idx + 1].title} if 0 <= idx < len(ordered) - 1 else None
    data["total_lessons"] = len(ordered)
    data["position_in_course"] = idx + 1 if idx >= 0 else 0
    data["bookmarks"] = [{"id": b.id, "sentence_index": b.sentence_index, "label": b.label, "note": b.note,
                          "created_at": b.created_at.isoformat() + "Z"} for b in db.scalars(
        select(Bookmark).where(Bookmark.user_id == user.id, Bookmark.lesson_id == lesson.id).order_by(Bookmark.sentence_index)).all()]
    data["notes"] = [note_out(n) for n in db.scalars(
        select(PersonalNote).where(PersonalNote.user_id == user.id, PersonalNote.lesson_id == lesson.id)
        .order_by(PersonalNote.updated_at.desc())).all()]
    action = db.scalar(select(PracticalAction).where(PracticalAction.lesson_id == lesson.id).order_by(PracticalAction.created_at))
    if action:
        completion = db.scalar(select(ActionCompletion).where(ActionCompletion.action_id == action.id,
                                                               ActionCompletion.user_id == user.id)
                               .order_by(ActionCompletion.completed_at.desc()))
        data["action"] = {"id": action.id, "title": action.title, "description": action.description,
                          "completed": bool(completion), "reflection": completion.reflection if completion else "",
                          "completed_at": completion.completed_at.isoformat() + "Z" if completion else None}
    else:
        data["action"] = None
    data["audio_assets"] = [{"id": a.id, "language": a.language, "provider": a.provider, "voice": a.voice,
                             "status": a.status, "duration_seconds": a.duration_seconds, "error": a.error,
                             "text_hash": a.text_hash} for a in db.scalars(
        select(AudioAsset).where(AudioAsset.lesson_id == lesson.id, AudioAsset.user_id == user.id,
                                 AudioAsset.status == "ready").order_by(AudioAsset.created_at.desc())).all()]
    quiz = db.scalar(select(Quiz).where(Quiz.lesson_id == lesson.id, Quiz.user_id == user.id))
    data["quiz_id"] = quiz.id if quiz else None
    data["course_quiz_id"] = db.scalar(select(Quiz.id).where(Quiz.course_id == course.id, Quiz.user_id == course.user_id))
    return data


@router.patch("/lessons/{lesson_id}")
def update_lesson(lesson_id: str, body: LessonUpdateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson, course = _lesson_for_edit(db, lesson_id, user)
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(status_code=422, detail="Lesson title cannot be empty.")
        lesson.title = body.title.strip()[:280]
    if body.summary is not None:
        lesson.summary = body.summary.strip()[:500]
    if "chapter_id" in body.model_fields_set:
        if body.chapter_id is None:
            lesson.chapter_id = None
        else:
            ch = db.get(Chapter, body.chapter_id)
            if not ch or ch.course_id != course.id:
                raise HTTPException(status_code=404, detail="Chapter not found in this course.")
            lesson.chapter_id = ch.id
    if body.position is not None:
        lesson.position = body.position
    if body.content is not None:
        if not isinstance(body.content.get("explanation"), list) and not isinstance(body.content.get("introduction"), dict):
            raise HTTPException(status_code=422, detail="Lesson content must keep the structured lesson format.")
        lesson.content = body.content
    course.updated_at = datetime.utcnow()
    db.commit()
    return lesson_out(db, lesson, user.id)


@router.post("/lessons/{lesson_id}/regenerate")
async def regenerate_lesson_route(lesson_id: str, body: RegenerateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson, _course = _lesson_for_edit(db, lesson_id, user)
    if body.mode not in MODES:
        raise HTTPException(status_code=422, detail="Mode must be auto, ollama or extractive.")
    try:
        updated = await regenerate_lesson(db, user, lesson, body.instructions.strip(), body.mode)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return lesson_out(db, updated, user.id)


@router.post("/lessons/{lesson_id}/translate")
async def translate_lesson_route(lesson_id: str, body: TranslateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson, _course = _lesson_for_edit(db, lesson_id, user)
    if body.language not in LANGS:
        raise HTTPException(status_code=422, detail="Supported languages are English, Tamil, Hindi and German.")
    if body.language == lesson.language:
        raise HTTPException(status_code=422, detail="The lesson is already in this language.")
    try:
        updated = await translate_lesson(db, user, lesson, body.language)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return lesson_out(db, updated, user.id)
