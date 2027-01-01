from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import can_view_course, get_current_user
from ..models import (
    ActionCompletion, Bookmark, Course, Document, Lesson, PersonalNote, PracticalAction, Profile,
    LearningProgress, User,
)
from ..schemas import ActionCompleteBody, BookmarkBody, NoteBody, NoteUpdateBody, ProgressBody
from ..serializers import note_out
from ..services.activity import log_activity

router = APIRouter(tags=["progress"])


@router.post("/progress/lessons/{lesson_id}")
def update_progress(lesson_id: str, body: ProgressBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.get(Lesson, lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    prog = db.scalar(select(LearningProgress).where(LearningProgress.user_id == user.id, LearningProgress.lesson_id == lesson.id))
    if not prog:
        prog = LearningProgress(user_id=user.id, course_id=course.id, lesson_id=lesson.id, status="in_progress", progress_percent=0)
        db.add(prog)
        db.flush()
    if body.last_position is not None:
        prog.last_position = body.last_position
    if body.seconds_delta:
        prog.seconds_spent = (prog.seconds_spent or 0) + body.seconds_delta
        log_activity(db, user.id, "lesson", body.seconds_delta / 60.0, ref_id=lesson.id)
    if body.progress_percent is not None:
        prog.progress_percent = max(prog.progress_percent or 0, body.progress_percent) if prog.status != "completed" else 100
        if prog.progress_percent >= 100:
            prog.status = "completed"
            prog.completed_at = prog.completed_at or datetime.utcnow()
        elif prog.status != "completed":
            prog.status = "in_progress"
    if body.completed:
        prog.status = "completed"
        prog.progress_percent = 100
        prog.completed_at = prog.completed_at or datetime.utcnow()
        # Marking complete without tracked time still counts a small real study unit.
        if not body.seconds_delta:
            log_activity(db, user.id, "lesson", min(2.0, float(lesson.estimated_minutes or 5) / 5.0), ref_id=lesson.id)
    prog.updated_at = datetime.utcnow()
    db.commit()
    return {"lesson_id": lesson.id, "course_id": course.id, "status": prog.status, "progress_percent": prog.progress_percent,
            "seconds_spent": prog.seconds_spent, "last_position": prog.last_position,
            "completed_at": prog.completed_at.isoformat() + "Z" if prog.completed_at else None}


@router.post("/actions/{action_id}/complete")
def complete_action(action_id: str, body: ActionCompleteBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    action = db.get(PracticalAction, action_id)
    course = db.get(Course, action.course_id) if action else None
    if not action or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Practical action not found.")
    completion = ActionCompletion(action_id=action.id, user_id=user.id, reflection=body.reflection.strip())
    db.add(completion)
    db.flush()
    log_activity(db, user.id, "action", 4.0, ref_id=action.id)
    db.commit()
    return {"ok": True, "action_id": action.id, "completed": True, "reflection": completion.reflection,
            "completed_at": completion.completed_at.isoformat() + "Z"}


@router.get("/notes")
def list_notes(course_id: str | None = None, lesson_id: str | None = None, document_id: str | None = None,
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(PersonalNote).where(PersonalNote.user_id == user.id)
    if course_id:
        stmt = stmt.where(PersonalNote.course_id == course_id)
    if lesson_id:
        stmt = stmt.where(PersonalNote.lesson_id == lesson_id)
    if document_id:
        stmt = stmt.where(PersonalNote.document_id == document_id)
    rows = db.scalars(stmt.order_by(PersonalNote.updated_at.desc()).limit(300)).all()
    return {"notes": [note_out(n) for n in rows]}


def _check_refs(db, user, course_id, lesson_id, document_id):
    if course_id:
        c = db.get(Course, course_id)
        if not c or not can_view_course(db, c, user):
            raise HTTPException(status_code=404, detail="Course not found.")
    if lesson_id and not db.get(Lesson, lesson_id):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    if document_id:
        d = db.get(Document, document_id)
        if not d or d.user_id != user.id:
            raise HTTPException(status_code=404, detail="Document not found.")


@router.post("/notes", status_code=201)
def create_note(body: NoteBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _check_refs(db, user, body.course_id, body.lesson_id, body.document_id)
    note = PersonalNote(user_id=user.id, title=body.title.strip()[:300], content=body.content, tags=body.tags[:12],
                        course_id=body.course_id, lesson_id=body.lesson_id, document_id=body.document_id)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note_out(note)


@router.patch("/notes/{note_id}")
def update_note(note_id: str, body: NoteUpdateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    note = db.get(PersonalNote, note_id)
    if not note or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="Note not found.")
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(status_code=422, detail="Title cannot be empty.")
        note.title = body.title.strip()[:300]
    if body.content is not None:
        note.content = body.content
    if body.tags is not None:
        note.tags = body.tags[:12]
    note.updated_at = datetime.utcnow()
    db.commit()
    return note_out(note)


@router.delete("/notes/{note_id}")
def delete_note(note_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    note = db.get(PersonalNote, note_id)
    if not note or note.user_id != user.id:
        raise HTTPException(status_code=404, detail="Note not found.")
    db.delete(note)
    db.commit()
    return {"ok": True}


@router.post("/lessons/{lesson_id}/bookmarks", status_code=201)
def add_bookmark(lesson_id: str, body: BookmarkBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.get(Lesson, lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    existing = db.scalar(select(Bookmark).where(Bookmark.user_id == user.id, Bookmark.lesson_id == lesson.id,
                                                Bookmark.sentence_index == body.sentence_index))
    if existing:
        existing.label = body.label[:300]
        if body.note:
            existing.note = body.note[:1000]
        db.commit()
        b = existing
    else:
        b = Bookmark(user_id=user.id, lesson_id=lesson.id, sentence_index=body.sentence_index, label=body.label[:300], note=body.note[:1000])
        db.add(b)
        db.commit()
        db.refresh(b)
    return {"id": b.id, "sentence_index": b.sentence_index, "label": b.label, "note": b.note,
            "created_at": b.created_at.isoformat() + "Z"}


@router.delete("/bookmarks/{bookmark_id}")
def delete_bookmark(bookmark_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    b = db.get(Bookmark, bookmark_id)
    if not b or b.user_id != user.id:
        raise HTTPException(status_code=404, detail="Bookmark not found.")
    db.delete(b)
    db.commit()
    return {"ok": True}
