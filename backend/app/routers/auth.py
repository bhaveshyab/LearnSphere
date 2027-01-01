import hashlib
import hmac
import logging
import re
import secrets
import smtplib
import time
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import _account_from_supabase, ensure_profile, get_current_user, new_user_shell, utcnow, EMAIL_RE
from ..models import PasswordResetToken, Profile, User, UserPreference
from ..schemas import ForgotBody, LoginBody, RegisterBody, ResetBody, SupabaseBody
from ..security import create_access_token, hash_password, hash_token, make_reset_token, verify_password
from ..serializers import prefs_out, profile_out, user_out

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("learnsphere.auth")


def _send_reset_email(to: str, link: str) -> bool:
    if not settings.smtp_host:
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = "Reset your LearnSphere password"
        msg["From"] = settings.smtp_from
        msg["To"] = to
        msg.set_content(f"Hello,\n\nUse this link to reset your LearnSphere password. It expires in 30 minutes.\n\n{link}\n\nIf you did not ask for this, ignore this email.\n")
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("Could not send reset email: %s", exc)
        return False


@router.get("/status")
def auth_status():
    return {
        "local_auth": True, "registration": True,
        "google_enabled": bool(settings.google_client_id and settings.google_client_secret),
        "supabase_enabled": bool(settings.supabase_url and (settings.supabase_jwt_secret or settings.supabase_jwt_algs)),
        "password_reset_email": bool(settings.smtp_host),
        "reset_token_exposed": bool(settings.expose_reset_token and not settings.smtp_host),
    }


@router.post("/register")
def register(body: RegisterBody, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(status_code=422, detail="Enter your name (at least 2 characters).")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists. Sign in instead.")
    user = User(email=email, name=name[:100], password_hash=hash_password(body.password), auth_provider="local")
    db.add(user)
    db.flush()
    db.add(Profile(user_id=user.id))
    db.add(UserPreference(user_id=user.id))
    db.commit()
    db.refresh(user)
    return {"access_token": create_access_token(user.id, user.email), "token_type": "bearer", "user": user_out(user)}


@router.post("/login")
def login(body: LoginBody, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(body.password, user.password_hash):
        detail = "Email or password is incorrect."
        if user and not user.password_hash:
            detail = f"This account uses {user.auth_provider} sign-in. Use that button instead."
        raise HTTPException(status_code=401, detail=detail)
    return {"access_token": create_access_token(user.id, user.email), "token_type": "bearer", "user": user_out(user)}


@router.post("/forgot-password")
def forgot_password(body: ForgotBody, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    generic = {"ok": True, "message": "If an account exists for that email, a password reset link has been created."}
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        return generic
    if not user.password_hash:
        generic["message"] = f"That account signs in with {user.auth_provider}. Reset is not needed."
        return generic
    raw, token_hash = make_reset_token()
    db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash, expires_at=utcnow() + timedelta(minutes=30)))
    db.commit()
    link = f"{settings.frontend_url.rstrip('/')}/reset?token={raw}"
    sent = _send_reset_email(user.email, link)
    if not sent and settings.expose_reset_token and settings.environment == "development":
        generic.update({"dev_reset_token": raw, "reset_link": link,
                        "message": "Email is not configured, so this local development build returned the reset link directly."})
    return generic


@router.post("/reset-password")
def reset_password(body: ResetBody, db: Session = Depends(get_db)):
    token_hash = hash_token(body.token.strip())
    row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash,
                                                     PasswordResetToken.used_at.is_(None)))
    if not row or row.expires_at < utcnow():
        raise HTTPException(status_code=400, detail="This reset link is invalid or has expired. Request a new one.")
    user = db.get(User, row.user_id)
    if not user:
        raise HTTPException(status_code=400, detail="Account not found.")
    user.password_hash = hash_password(body.new_password)
    row.used_at = utcnow()
    for other in db.scalars(select(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
                                                             PasswordResetToken.used_at.is_(None))).all():
        other.used_at = utcnow()
    db.commit()
    return {"ok": True, "access_token": create_access_token(user.id, user.email), "token_type": "bearer", "user": user_out(user)}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    pref = db.get(UserPreference, user.id)
    return {"user": user_out(user), "profile": profile_out(profile, user), "preferences": prefs_out(pref)}


@router.post("/supabase")
def supabase_login(body: SupabaseBody, db: Session = Depends(get_db)):
    """Exchange a Supabase Auth access token for a LearnSphere session token."""
    if not settings.supabase_url:
        raise HTTPException(status_code=503, detail="Supabase Auth is not configured on this server.")
    try:
        user = _account_from_supabase(db, body.access_token)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    return {"access_token": create_access_token(user.id, user.email), "token_type": "bearer", "user": user_out(user)}


def _oauth_state() -> str:
    ts = str(int(time.time()))
    sig = hmac.new(settings.secret_key.encode(), ts.encode(), hashlib.sha256).hexdigest()[:20]
    return f"{ts}.{sig}"


def _verify_oauth_state(state: str) -> bool:
    try:
        ts, sig = state.split(".", 1)
        if abs(time.time() - int(ts)) > 600:
            return False
        expected = hmac.new(settings.secret_key.encode(), ts.encode(), hashlib.sha256).hexdigest()[:20]
        return hmac.compare_digest(sig, expected)
    except Exception:
        return False


@router.get("/oauth/google/start")
def google_start():
    if not (settings.google_client_id and settings.google_client_secret):
        raise HTTPException(status_code=503, detail="Google sign-in is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.")
    params = {
        "client_id": settings.google_client_id, "redirect_uri": settings.backend_url.rstrip("/") + "/api/auth/oauth/google/callback",
        "response_type": "code", "scope": "openid email profile", "state": _oauth_state(),
        "access_type": "online", "prompt": "select_account",
    }
    return {"authorize_url": "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)}


@router.get("/oauth/google/callback")
def google_callback(code: str | None = None, state: str | None = None, error: str | None = None, db: Session = Depends(get_db)):
    front = settings.frontend_url.rstrip("/") + "/auth/callback"
    if error or not code or not state or not _verify_oauth_state(state):
        return RedirectResponse(front + "?" + urlencode({"error": error or "Google sign-in could not be verified."}))
    try:
        r = httpx.post("https://oauth2.googleapis.com/token", data={
            "code": code, "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
            "redirect_uri": settings.backend_url.rstrip("/") + "/api/auth/oauth/google/callback",
            "grant_type": "authorization_code"}, timeout=20)
        r.raise_for_status()
        access = r.json().get("access_token")
        info = httpx.get("https://www.googleapis.com/oauth2/v3/userinfo", headers={"Authorization": f"Bearer {access}"}, timeout=20)
        info.raise_for_status()
        data = info.json()
        email = (data.get("email") or "").lower()
        if not email or not data.get("email_verified", False):
            raise ValueError("Google account email is not verified.")
        user = db.scalar(select(User).where(User.email == email))
        if not user:
            user = new_user_shell(db, user_id="", email=email, name=data.get("name") or email.split("@")[0], auth_provider="google")
            user.avatar_url = data.get("picture")
            db.commit()
        elif not user.avatar_url and data.get("picture"):
            user.avatar_url = data.get("picture")
            db.commit()
        token = create_access_token(user.id, user.email)
        return RedirectResponse(front + "?" + urlencode({"token": token}))
    except Exception as exc:
        logger.warning("Google OAuth failed: %s", exc)
        return RedirectResponse(front + "?" + urlencode({"error": "Google sign-in failed. Try again or use email."}))
