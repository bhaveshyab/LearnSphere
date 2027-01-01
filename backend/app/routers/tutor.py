from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import can_view_course, get_current_user
from ..models import Course, Document, Lesson, TutorConversation, TutorMessage, User
from ..schemas import ConversationBody, MessageBody, QuickAskBody
from ..services.courses import collect_citations, course_doc_ids
from ..services.tutor import MODE_INSTRUCTIONS, answer_question

router = APIRouter(prefix="/tutor", tags=["tutor"])


def _conv_out(c: TutorConversation, db: Session) -> dict:
    count = db.scalar(select(func.count()).select_from(TutorMessage).where(TutorMessage.conversation_id == c.id)) or 0
    last = db.scalar(select(TutorMessage).where(TutorMessage.conversation_id == c.id).order_by(TutorMessage.created_at.desc()).limit(1))
    return {"id": c.id, "title": c.title, "course_id": c.course_id, "document_id": c.document_id,
            "message_count": count, "last_message": (last.content[:120] if last else ""),
            "created_at": c.created_at.isoformat() + "Z", "updated_at": c.updated_at.isoformat() + "Z"}


def _msg_out(m: TutorMessage) -> dict:
    return {"id": m.id, "conversation_id": m.conversation_id, "role": m.role, "content": m.content,
            "citations": m.citations or [], "mode": m.mode, "created_at": m.created_at.isoformat() + "Z"}


def _owned_conv(db, conv_id: str, user: User) -> TutorConversation:
    c = db.get(TutorConversation, conv_id)
    if not c or c.user_id != user.id:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return c


@router.get("/conversations")
def list_conversations(course_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(TutorConversation).where(TutorConversation.user_id == user.id)
    if course_id:
        stmt = stmt.where(TutorConversation.course_id == course_id)
    rows = db.scalars(stmt.order_by(TutorConversation.updated_at.desc()).limit(100)).all()
    return {"conversations": [_conv_out(c, db) for c in rows]}


@router.post("/conversations", status_code=201)
def create_conversation(body: ConversationBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    title = (body.title or "New conversation").strip()[:200]
    if body.course_id:
        course = db.get(Course, body.course_id)
        if not course or course.user_id != user.id:
            raise HTTPException(status_code=404, detail="Course not found.")
        if title == "New conversation":
            title = f"Ask about {course.title}"[:200]
    if body.document_id:
        doc = db.get(Document, body.document_id)
        if not doc or doc.user_id != user.id:
            raise HTTPException(status_code=404, detail="Document not found.")
        if title == "New conversation":
            title = f"Ask about {doc.title}"[:200]
    conv = TutorConversation(user_id=user.id, course_id=body.course_id, document_id=body.document_id, title=title)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return _conv_out(conv, db)


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _owned_conv(db, conv_id, user)
    data = _conv_out(conv, db)
    data["messages"] = [_msg_out(m) for m in sorted(conv.messages, key=lambda m: m.created_at)]
    if conv.course_id:
        c = db.get(Course, conv.course_id)
        data["course_title"] = c.title if c else None
    if conv.document_id:
        d = db.get(Document, conv.document_id)
        data["document_title"] = d.title if d else None
    return data


@router.patch("/conversations/{conv_id}")
def rename_conversation(conv_id: str, body: dict, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _owned_conv(db, conv_id, user)
    title = str(body.get("title") or "").strip()
    if len(title) < 1:
        raise HTTPException(status_code=422, detail="Title cannot be empty.")
    conv.title = title[:200]
    db.commit()
    return _conv_out(conv, db)


@router.delete("/conversations/{conv_id}")
def delete_conversation(conv_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _owned_conv(db, conv_id, user)
    db.delete(conv)
    db.commit()
    return {"ok": True}


@router.post("/conversations/{conv_id}/messages")
async def send_message(conv_id: str, body: MessageBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _owned_conv(db, conv_id, user)
    if body.mode not in MODE_INSTRUCTIONS:
        raise HTTPException(status_code=422, detail="Unknown tutor mode.")
    history = [{"role": m.role, "content": m.content} for m in sorted(conv.messages, key=lambda m: m.created_at)][-8:]
    user_msg = TutorMessage(conversation_id=conv.id, user_id=user.id, role="user", content=body.content.strip(), mode=body.mode)
    db.add(user_msg)
    if conv.title == "New conversation":
        conv.title = body.content.strip()[:60]
    conv.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user_msg)
    try:
        result = await answer_question(db, user, body.content.strip(), course_id=conv.course_id,
                                       document_id=conv.document_id if not conv.course_id else None,
                                       mode=body.mode, history=history)
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"The tutor could not answer: {type(exc).__name__}") from exc
    assistant = TutorMessage(conversation_id=conv.id, user_id=user.id, role="assistant", content=result["content"],
                             citations=result["citations"], mode=result["mode"])
    db.add(assistant)
    conv.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(assistant)
    return {"user_message": _msg_out(user_msg), "message": _msg_out(assistant), "notice": result.get("notice", ""),
            "conversation": _conv_out(conv, db)}


def _lesson_context(lesson: Lesson) -> str:
    c = lesson.content or {}
    parts = [lesson.title, lesson.summary or ""]
    intro = c.get("introduction")
    if isinstance(intro, dict):
        parts.append(intro.get("text") or "")
    for b in c.get("explanation") or []:
        if isinstance(b, dict):
            parts.append(b.get("text") or "")
    for kc in c.get("key_concepts") or []:
        parts.append(f"{kc.get('term')}: {kc.get('definition')}")
    for b in c.get("takeaways") or []:
        if isinstance(b, dict):
            parts.append(b.get("text") or "")
    return "\n".join(p for p in parts if p)


@router.post("/quick")
async def quick_ask(body: QuickAskBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """One-shot grounded answer used by the audio player's voice interruption."""
    lesson = db.get(Lesson, body.lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    if body.mode not in MODE_INSTRUCTIONS:
        raise HTTPException(status_code=422, detail="Unknown tutor mode.")
    doc_ids = course_doc_ids(course) if course.user_id == user.id else []
    try:
        result = await answer_question(db, user, body.question.strip(), document_ids=doc_ids if course.user_id == user.id else [],
                                       course_id=None, mode=body.mode, lesson_context=_lesson_context(lesson))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"The tutor could not answer: {type(exc).__name__}") from exc
    result["suggested_followup"] = "Would you like another example, or should we continue the lesson?"
    return result
