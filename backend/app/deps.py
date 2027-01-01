import re
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import Profile, StudyGroup, GroupMember, User, UserPreference
from .security import decode_access_token

bearer = HTTPBearer(auto_error=False)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_user_shell(db: Session, *, user_id: str, email: str, name: str, auth_provider: str) -> User:
    from .models import new_id
    user = User(id=user_id or new_id(), email=email.lower().strip(), name=(name or email.split("@")[0])[:100],
                auth_provider=auth_provider, password_hash=None)
    db.add(user)
    db.flush()
    db.add(Profile(user_id=user.id))
    db.add(UserPreference(user_id=user.id))
    db.commit()
    db.refresh(user)
    return user


def _account_from_supabase(db: Session, token: str) -> User:
    if not settings.supabase_url:
        raise ValueError("Supabase is not configured")
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise ValueError("Bad token header") from exc
    alg = header.get("alg", "")
    allowed = [a.strip() for a in settings.supabase_jwt_algs.split(",") if a.strip()]
    if alg not in allowed:
        raise ValueError("Token algorithm not allowed")
    if alg.startswith("HS"):
        if not settings.supabase_jwt_secret:
            raise ValueError("SUPABASE_JWT_SECRET is not set")
        payload = jwt.decode(token, settings.supabase_jwt_secret, algorithms=[alg], audience="authenticated",
                             options={"require": ["exp", "sub"]})
    else:
        jwks = jwt.PyJWKClient(f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json", cache_keys=True)
        key = jwks.get_signing_key_from_jwt(token).key
        payload = jwt.decode(token, key, algorithms=[alg], audience="authenticated", options={"require": ["exp", "sub"]})
    sub = str(payload.get("sub"))
    email = (payload.get("email") or f"{sub}@supabase.local").lower()
    meta = payload.get("user_metadata") or {}
    name = meta.get("full_name") or meta.get("name") or email.split("@")[0]
    user = db.get(User, sub) or db.query(User).filter(User.email == email).first()
    if not user:
        return new_user_shell(db, user_id=sub, email=email, name=name, auth_provider="supabase")
    if user.auth_provider == "local":
        # A local account with the same verified email keeps its password login; do not merge identities silently.
        raise ValueError("This email already has a local account")
    return user


def _resolve_token(db: Session, token: str) -> User:
    try:
        payload = decode_access_token(token)
        user = db.get(User, str(payload["sub"]))
        if user:
            return user
    except ValueError:
        pass
    user = _account_from_supabase(db, token)
    return user


def get_current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not cred or not cred.credentials:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    try:
        return _resolve_token(db, cred.credentials)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=f"Session is invalid or expired. {exc}") from exc


def get_optional_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User | None:
    if not cred or not cred.credentials:
        return None
    try:
        return _resolve_token(db, cred.credentials)
    except ValueError:
        return None


def ensure_profile(db: Session, user: User) -> Profile:
    profile = db.get(Profile, user.id)
    if not profile:
        profile = Profile(user_id=user.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    if not db.get(UserPreference, user.id):
        db.add(UserPreference(user_id=user.id))
        db.commit()
    return profile


def is_group_member(db: Session, group_id: str, user_id: str) -> bool:
    return db.query(GroupMember).filter(GroupMember.group_id == group_id, GroupMember.user_id == user_id).first() is not None


def can_view_course(db: Session, course, user: User | None) -> bool:
    if course is None:
        return False
    if course.is_curated or (course.is_public and course.status == "published"):
        return True
    if not user:
        return False
    if course.user_id == user.id:
        return True
    # Shared with a study group the user belongs to
    from .models import SharedCourse
    row = (db.query(SharedCourse).join(GroupMember, GroupMember.group_id == SharedCourse.group_id)
           .filter(SharedCourse.course_id == course.id, GroupMember.user_id == user.id).first())
    return row is not None


def can_access_quiz(db: Session, quiz, user: User) -> bool:
    if quiz.user_id == user.id:
        return True
    if quiz.course_id:
        from .models import SharedCourse
        row = (db.query(SharedCourse).join(GroupMember, GroupMember.group_id == SharedCourse.group_id)
               .filter(SharedCourse.course_id == quiz.course_id, GroupMember.user_id == user.id).first())
        return row is not None
    return False
