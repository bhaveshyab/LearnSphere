import json
import re
from datetime import datetime
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import can_view_course, get_current_user
from ..models import Course, FlashcardDeck, Integration, PersonalNote, Quiz, User
from ..schemas import NotionExportBody
from ..services.crypto import decrypt_secret, encrypt_secret
from ..services.exports import (
    _all_cites, _lesson_text, anki_tsv, course_json, course_markdown, course_pdf, obsidian_zip, readwise_csv,
)

router = APIRouter(prefix="/exports", tags=["exports"])


def _safe_name(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|\s]+', "-", text or "learnsphere").strip("-")[:80] or "learnsphere"


def _download(content: bytes | str, media_type: str, filename: str) -> Response:
    data = content.encode("utf-8") if isinstance(content, str) else content
    return Response(content=data, media_type=media_type,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})


def _course_export(db, course_id: str, user: User):
    course = db.get(Course, course_id)
    if not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Course not found.")
    chapters = sorted(course.chapters, key=lambda c: c.position)
    lessons = sorted(course.lessons, key=lambda l: l.position)
    return course, chapters, lessons


@router.get("/course/{course_id}")
def export_course(course_id: str, format: str = "md", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course, chapters, lessons = _course_export(db, course_id, user)
    base = _safe_name(course.title)
    if format == "md":
        return _download(course_markdown(course, chapters, lessons), "text/markdown; charset=utf-8", base + ".md")
    if format == "txt":
        md = course_markdown(course, chapters, lessons)
        txt = re.sub(r"[*_`>#]+", "", md)
        return _download(txt, "text/plain; charset=utf-8", base + ".txt")
    if format == "json":
        quiz = db.scalar(select(Quiz).where(Quiz.course_id == course.id, Quiz.user_id == course.user_id)) if course.user_id else None
        deck = db.scalar(select(FlashcardDeck).where(FlashcardDeck.course_id == course.id, FlashcardDeck.user_id == course.user_id)) if course.user_id else None
        return _download(course_json(course, chapters, lessons, quiz, deck), "application/json", base + ".json")
    if format == "pdf":
        return _download(course_pdf(course, chapters, lessons), "application/pdf", base + ".pdf")
    if format == "zip":
        return _download(obsidian_zip(course, chapters, lessons), "application/zip", base + "-obsidian.zip")
    if format == "readwise":
        return _download(readwise_csv(course, lessons), "text/csv; charset=utf-8", base + "-readwise.csv")
    raise HTTPException(status_code=422, detail="Format must be md, txt, json, pdf, zip (Obsidian) or readwise (CSV).")


@router.get("/lesson/{lesson_id}")
def export_lesson(lesson_id: str, format: str = "md", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..models import Lesson
    lesson = db.get(Lesson, lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    base = _safe_name(lesson.title)
    if format in ("md", "txt"):
        text = f"# {course.title}\n\n" + _lesson_text(lesson, lesson.position + 1)
        if format == "txt":
            text = re.sub(r"[*_`>#]+", "", text)
        return _download(text, "text/markdown; charset=utf-8" if format == "md" else "text/plain; charset=utf-8",
                         base + "." + format)
    if format == "json":
        return _download(json.dumps({"course": course.title, "title": lesson.title, "summary": lesson.summary,
                                     "content": lesson.content, "generation_note": lesson.generation_note},
                                    ensure_ascii=False, indent=2), "application/json", base + ".json")
    raise HTTPException(status_code=422, detail="Format must be md, txt or json.")


@router.get("/decks/{deck_id}/anki")
def export_anki(deck_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    deck = db.get(FlashcardDeck, deck_id)
    if not deck or deck.user_id != user.id:
        raise HTTPException(status_code=404, detail="Deck not found.")
    return _download(anki_tsv(deck), "text/tab-separated-values; charset=utf-8", _safe_name(deck.title) + "-anki.txt")


@router.get("/notes")
def export_notes(format: str = "md", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    notes = db.scalars(select(PersonalNote).where(PersonalNote.user_id == user.id).order_by(PersonalNote.updated_at.desc())).all()
    if format == "json":
        data = [{"title": n.title, "content": n.content, "tags": n.tags or [], "course_id": n.course_id,
                 "lesson_id": n.lesson_id, "document_id": n.document_id, "updated_at": n.updated_at.isoformat() + "Z"} for n in notes]
        return _download(json.dumps(data, ensure_ascii=False, indent=2), "application/json", "learnsphere-notes.json")
    if format in ("md", "txt"):
        lines = ["# My LearnSphere Notes", ""]
        for n in notes:
            lines += [f"## {n.title}", "", f"*Updated {n.updated_at.strftime('%Y-%m-%d')}*", "", n.content or "", ""]
            if n.tags:
                lines += ["Tags: " + ", ".join(n.tags), ""]
        text = "\n".join(lines)
        if format == "txt":
            text = re.sub(r"[*_`>#]+", "", text)
        return _download(text, "text/markdown; charset=utf-8" if format == "md" else "text/plain; charset=utf-8",
                         "learnsphere-notes." + format)
    raise HTTPException(status_code=422, detail="Format must be md, txt or json.")


def _notion_blocks(course, chapters, lessons) -> tuple[list[dict], list[dict]]:
    """Return (page properties, children blocks). Keeps each request within Notion's 100-block limit."""
    def text_block(block_type: str, text: str, extra: dict | None = None) -> dict:
        text = (text or "").strip()
        if not text:
            return None
        rich = [{"type": "text", "text": {"content": text[:1900]}}]
        obj = {"object": "block", "type": block_type, block_type: {"rich_text": rich}}
        if extra:
            obj[block_type].update(extra)
        return obj

    blocks: list[dict] = []
    if course.overview:
        blocks.append(text_block("paragraph", course.overview))
    if course.objectives:
        blocks.append(text_block("heading_2", "Learning objectives"))
        for o in course.objectives[:8]:
            blocks.append(text_block("bulleted_list_item", o))
    by_ch: dict = {}
    for l in lessons:
        by_ch.setdefault(l.chapter_id, []).append(l)
    for ci, ch in enumerate(chapters, 1):
        blocks.append(text_block("heading_1", f"Chapter {ci}: {ch.title}"))
        if ch.summary:
            blocks.append(text_block("paragraph", ch.summary))
        for l in by_ch.get(ch.id, []):
            blocks.append(text_block("heading_2", l.title))
            c = l.content or {}
            intro = c.get("introduction") or {}
            if isinstance(intro, dict) and intro.get("text"):
                blocks.append(text_block("paragraph", intro["text"]))
            for b in c.get("explanation") or []:
                if isinstance(b, dict) and b.get("text"):
                    blocks.append(text_block("paragraph", b["text"]))
                    for cite in (b.get("citations") or [])[:2]:
                        blocks.append(text_block("quote", f"{cite.get('label', 'Source')}: {cite.get('quote', '')}"))
            for kc in c.get("key_concepts") or []:
                blocks.append(text_block("bulleted_list_item", f"{kc.get('term')}: {kc.get('definition')}"))
            for b in c.get("takeaways") or []:
                if isinstance(b, dict) and b.get("text"):
                    blocks.append(text_block("bulleted_list_item", "Takeaway: " + b["text"]))
            action = c.get("action") or {}
            if action.get("title"):
                blocks.append(text_block("callout", f"Practical action: {action['title']} — {action.get('description', '')}",
                                         {"icon": {"emoji": "🛠️"}}))
    blocks = [b for b in blocks if b]
    props = {"title": {"title": [{"text": {"content": course.title[:200]}}]}}
    return props, blocks


def _notion_request(method: str, url: str, token: str, payload=None) -> dict:
    try:
        r = httpx.request(method, url, headers={"Authorization": f"Bearer {token}", "Notion-Version": "2022-06-28",
                                                "Content-Type": "application/json"}, json=payload, timeout=30)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach Notion: {type(exc).__name__}") from exc
    if r.status_code >= 400:
        try:
            msg = r.json().get("message", r.text[:200])
        except Exception:
            msg = r.text[:200]
        if r.status_code == 401:
            raise HTTPException(status_code=400, detail="Notion rejected the integration token. Check that you copied it correctly.")
        raise HTTPException(status_code=502, detail=f"Notion returned HTTP {r.status_code}: {msg}")
    return r.json()


@router.post("/notion")
def export_notion(body: NotionExportBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    course, chapters, lessons = _course_export(db, body.course_id, user)
    props, blocks = _notion_blocks(course, chapters, lessons)
    page = _notion_request("POST", "https://api.notion.com/v1/pages", body.token.strip(), {
        "parent": {"page_id": body.parent_page_id.strip()}, "properties": props, "children": blocks[:100],
    })
    page_id = page.get("id")
    if not page_id:
        raise HTTPException(status_code=502, detail="Notion did not return a page id.")
    for i in range(100, len(blocks), 100):
        _notion_request("PATCH", f"https://api.notion.com/v1/blocks/{page_id}/children", body.token.strip(),
                        {"children": blocks[i:i + 100]})
    if body.remember:
        integ = db.scalar(select(Integration).where(Integration.user_id == user.id, Integration.provider == "notion"))
        if not integ:
            integ = Integration(user_id=user.id, provider="notion", status="connected")
            db.add(integ)
        integ.account_name = f"Parent page {body.parent_page_id[:8]}…"
        integ.config = {"parent_page_id": body.parent_page_id.strip(), "last_export_page_id": page_id,
                        "last_export_at": datetime.utcnow().isoformat() + "Z", "last_course": course.title}
        integ.encrypted_credentials = encrypt_secret(body.token.strip())
        db.commit()
    return {"ok": True, "page_id": page_id, "url": page.get("url"), "blocks": len(blocks)}


@router.get("/notion/status")
def notion_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    integ = db.scalar(select(Integration).where(Integration.user_id == user.id, Integration.provider == "notion"))
    if not integ:
        return {"connected": False}
    token = decrypt_secret(integ.encrypted_credentials)
    cfg = integ.config or {}
    return {"connected": bool(token), "account_name": integ.account_name, "parent_page_id": cfg.get("parent_page_id"),
            "last_export_page_id": cfg.get("last_export_page_id"), "last_export_at": cfg.get("last_export_at"),
            "last_course": cfg.get("last_course"), "has_token": bool(token)}


@router.delete("/notion")
def disconnect_notion(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    integ = db.scalar(select(Integration).where(Integration.user_id == user.id, Integration.provider == "notion"))
    if integ:
        db.delete(integ)
        db.commit()
    return {"ok": True}
