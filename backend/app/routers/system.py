import hashlib
import importlib.util
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import engine, get_db
from ..deps import _resolve_token, can_view_course, get_current_user
from ..models import AudioAsset, Course, Document, Lesson, User
from ..schemas import TTSBody
from ..serializers import course_brief
from ..services.ai import ai_status
from ..services.rag import local_embedding, lexical_score, cosine

logger = logging.getLogger("learnsphere.audio")
router = APIRouter(tags=["system"])

EDGE_VOICES = {"en": "en-US-AriaNeural", "ta": "ta-IN-PallaviNeural", "hi": "hi-IN-SwaraNeural", "de": "de-DE-KatjaNeural"}
LANG_NAMES = {"en": "English", "ta": "Tamil", "hi": "Hindi", "de": "German"}


@router.get("/system/status")
async def system_status():
    ai = await ai_status()
    db_name = engine.dialect.name
    edge_installed = importlib.util.find_spec("edge_tts") is not None
    return {
        "app": settings.app_name, "environment": settings.environment, "database": db_name,
        "database_mode": "Supabase/PostgreSQL" if db_name == "postgresql" else "local SQLite (development fallback)",
        "pgvector": db_name == "postgresql",
        "ai": ai,
        "tts": {"provider": settings.tts_provider, "edge_installed": edge_installed,
                "edge_ready": settings.tts_provider == "edge" and edge_installed,
                "browser_fallback": True,
                "message": ("Server audio downloads use edge-tts (free, no key, needs internet)." if settings.tts_provider == "edge" and edge_installed
                            else "Browser narration is active. Set TTS_PROVIDER=edge to generate downloadable MP3 files.")},
        "storage": {"backend": "supabase" if settings.storage_backend.lower() == "supabase" and settings.supabase_url and settings.supabase_service_role_key else "local",
                    "message": "Files are stored locally on the backend." if settings.storage_backend.lower() != "supabase" else "Files are stored in Supabase Storage when credentials are valid."},
        "auth": {"local": True, "google": bool(settings.google_client_id and settings.google_client_secret),
                 "supabase": bool(settings.supabase_url), "email_reset": bool(settings.smtp_host)},
        "supabase_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
        "languages": [{"code": k, "name": v} for k, v in LANG_NAMES.items()],
    }


@router.get("/integrations/status")
async def integrations_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ai = await ai_status()
    edge_installed = importlib.util.find_spec("edge_tts") is not None
    return {"integrations": [
        {"id": "ollama", "name": "Ollama (local LLM)", "status": "connected" if ai["reachable"] and ai["model_available"] else "needs_setup",
         "detail": ai["message"], "setup": "Install Ollama, run `ollama pull " + settings.ollama_model + "`, keep `ollama serve` running, and set OLLAMA_MODEL."},
        {"id": "notion", "name": "Notion", "status": "ready", "detail": "Export any course to a Notion page with an integration token and parent page id.",
         "setup": "Create a Notion integration at notion.so/my-integrations, share the target page with it, then paste the token and page id in the export dialog."},
        {"id": "obsidian", "name": "Obsidian", "status": "ready", "detail": "Export a linked Markdown vault as a ZIP. Open the folder as an Obsidian vault.",
         "setup": "No external configuration needed."},
        {"id": "anki", "name": "Anki", "status": "ready", "detail": "Export decks as Anki-compatible tab-separated text with Front, Back, Concept and Source columns.",
         "setup": "No external configuration needed. Import the file in Anki with tab separator."},
        {"id": "readwise", "name": "Readwise", "status": "ready", "detail": "Export highlights and takeaways as Readwise-compatible CSV.",
         "setup": "No external configuration needed. Import the CSV in Readwise."},
        {"id": "edge_tts", "name": "edge-tts (downloadable audio)", "status": "connected" if settings.tts_provider == "edge" and edge_installed else "needs_setup",
         "detail": "MP3 narration generation is enabled." if settings.tts_provider == "edge" and edge_installed else "Browser narration is active; server MP3 generation is off.",
         "setup": "Set TTS_PROVIDER=edge. edge-tts is free and needs internet but no API key. Lesson text is sent to Microsoft's online voice service."},
        {"id": "supabase", "name": "Supabase (database, auth, storage)", "status": "connected" if settings.supabase_url and settings.supabase_service_role_key else "needs_setup",
         "detail": "Supabase is configured." if settings.supabase_url else "Running on local SQLite with local JWT auth and local file storage.",
         "setup": "Create a Supabase project, set DATABASE_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY; apply backend/supabase/security.sql. See README."},
        {"id": "google", "name": "Google sign-in", "status": "connected" if settings.google_client_id and settings.google_client_secret else "needs_setup",
         "detail": "Google OAuth is configured." if settings.google_client_id else "Email and password sign-in is active. Google sign-in needs OAuth credentials.",
         "setup": "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET. Authorized redirect URI: <BACKEND_URL>/api/auth/oauth/google/callback"},
        {"id": "smtp", "name": "Password reset email", "status": "connected" if settings.smtp_host else "needs_setup",
         "detail": "Reset emails are sent over SMTP." if settings.smtp_host else "No SMTP server. In development the reset link is shown directly after the request.",
         "setup": "Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD and SMTP_FROM. Set EXPOSE_RESET_TOKEN=false in production."},
    ]}


def _script_parts(lesson: Lesson) -> tuple[list[str], str]:
    c = lesson.content or {}
    parts = [lesson.title]
    intro = c.get("introduction")
    if isinstance(intro, dict) and intro.get("text"):
        parts.append(intro["text"])
    for b in c.get("explanation") or []:
        if isinstance(b, dict) and b.get("text"):
            parts.append(b["text"])
    kcs = c.get("key_concepts") or []
    if kcs:
        parts.append("Key concepts.")
        for kc in kcs:
            parts.append(f"{kc.get('term')}. {kc.get('definition')}")
    tks = c.get("takeaways") or []
    if tks:
        parts.append("Important takeaways.")
        for b in tks:
            if isinstance(b, dict) and b.get("text"):
                parts.append(b["text"])
    script = "\n\n".join(p.strip() for p in parts if p and p.strip())
    return parts, script


def _user_from_query(token: str | None, db: Session) -> User:
    if not token:
        raise HTTPException(status_code=401, detail="A token is required to play audio.")
    try:
        return _resolve_token(db, token)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid audio token.") from exc


@router.get("/audio/status")
def audio_status():
    edge_installed = importlib.util.find_spec("edge_tts") is not None
    return {"provider": settings.tts_provider, "edge_installed": edge_installed,
            "server_generation": settings.tts_provider == "edge" and edge_installed,
            "voices": EDGE_VOICES, "languages": LANG_NAMES,
            "message": ("Server MP3 generation is ready with edge-tts." if settings.tts_provider == "edge" and edge_installed
                        else "Browser narration is active. Downloadable audio needs TTS_PROVIDER=edge.")}


@router.get("/audio/lessons/{lesson_id}")
def lesson_audio_assets(lesson_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.get(Lesson, lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    assets = db.scalars(select(AudioAsset).where(AudioAsset.lesson_id == lesson.id, AudioAsset.user_id == user.id,
                                                 AudioAsset.status == "ready").order_by(AudioAsset.created_at.desc())).all()
    return {"assets": [{"id": a.id, "language": a.language, "provider": a.provider, "voice": a.voice, "duration_seconds": a.duration_seconds,
                        "text_hash": a.text_hash, "created_at": a.created_at.isoformat() + "Z"} for a in assets]}


@router.post("/audio/lessons/{lesson_id}")
async def generate_lesson_audio(lesson_id: str, body: TTSBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lesson = db.get(Lesson, lesson_id)
    course = db.get(Course, lesson.course_id) if lesson else None
    if not lesson or not course or not can_view_course(db, course, user):
        raise HTTPException(status_code=404, detail="Lesson not found.")
    if settings.tts_provider != "edge" or importlib.util.find_spec("edge_tts") is None:
        raise HTTPException(status_code=409, detail="Server audio generation is off. Set TTS_PROVIDER=edge in backend/.env to create downloadable MP3 files. Browser narration works without it.")
    lang = (body.language or lesson.language or "en").lower()[:5]
    if lang != (lesson.language or "en"):
        raise HTTPException(status_code=422, detail="The lesson text is in another language. Translate or regenerate the lesson in this language first.")
    if lang not in EDGE_VOICES:
        raise HTTPException(status_code=422, detail="Audio supports English, Tamil, Hindi and German.")
    voice = (body.voice or EDGE_VOICES[lang]).strip()
    parts, script = _script_parts(lesson)
    if not script.strip():
        raise HTTPException(status_code=409, detail="This lesson has no narration text.")
    text_hash = hashlib.sha256((voice + "\n" + script).encode("utf-8")).hexdigest()
    existing = db.scalar(select(AudioAsset).where(AudioAsset.lesson_id == lesson.id, AudioAsset.user_id == user.id,
                                                  AudioAsset.text_hash == text_hash, AudioAsset.status == "ready",
                                                  AudioAsset.language == lang, AudioAsset.voice == voice))
    if existing and existing.file_path and (settings.audio_path / existing.file_path).exists():
        return _asset_out(existing)
    import edge_tts
    filename = f"{lesson.id}-{user.id[:8]}-{text_hash[:10]}.mp3"
    target = settings.audio_path / filename
    try:
        communicate = edge_tts.Communicate(script[:9000], voice)
        await communicate.save(str(target))
        if not target.exists() or target.stat().st_size < 500:
            raise RuntimeError("edge-tts returned an empty audio file.")
    except Exception as exc:
        logger.warning("edge-tts failed: %s", exc)
        # Remove any partial file and report the real failure. The browser player remains available.
        try:
            target.unlink(missing_ok=True)
        except Exception:
            pass
        raise HTTPException(status_code=502, detail=("Could not generate MP3 audio with edge-tts. It needs internet access and may be blocked on this network. "
                                                     "Use the Browser voice option instead.")) from exc
    asset = AudioAsset(user_id=user.id, lesson_id=lesson.id, language=lang, provider="edge", voice=voice,
                       file_path=filename, duration_seconds=0, status="ready", text_hash=text_hash)
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return _asset_out(asset)


def _asset_out(a: AudioAsset) -> dict:
    return {"id": a.id, "lesson_id": a.lesson_id, "language": a.language, "provider": a.provider, "voice": a.voice,
            "duration_seconds": a.duration_seconds, "text_hash": a.text_hash, "status": a.status,
            "created_at": a.created_at.isoformat() + "Z"}


@router.get("/audio/assets/{asset_id}/file")
def audio_file(asset_id: str, token: str | None = Query(default=None), db: Session = Depends(get_db)):
    user = _user_from_query(token, db)
    asset = db.get(AudioAsset, asset_id)
    if not asset or asset.user_id != user.id or asset.status != "ready" or not asset.file_path:
        raise HTTPException(status_code=404, detail="Audio file not found.")
    path = settings.audio_path / asset.file_path
    if not path.exists():
        raise HTTPException(status_code=404, detail="Audio file is missing from the cache. Generate it again.")
    return FileResponse(path, media_type="audio/mpeg", filename=f"learnsphere-lesson-{asset.lesson_id[:8]}.mp3")


@router.delete("/audio/assets/{asset_id}")
def delete_audio_asset(asset_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    asset = db.get(AudioAsset, asset_id)
    if not asset or asset.user_id != user.id:
        raise HTTPException(status_code=404, detail="Audio asset not found.")
    try:
        if asset.file_path:
            (settings.audio_path / asset.file_path).unlink(missing_ok=True)
    except Exception:
        pass
    db.delete(asset)
    db.commit()
    return {"ok": True}
