from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ensure_profile, get_current_user
from ..models import LearningGoal, Profile, User, UserPreference
from ..schemas import ChangePasswordBody, GoalBody, OnboardingBody, PreferencesBody, UserUpdateBody
from ..security import hash_password, verify_password
from ..serializers import prefs_out, profile_out, user_out

router = APIRouter(prefix="/users", tags=["users"])
LANGS = {"en", "ta", "hi", "de"}
STYLES = {"reading", "listening", "interactive", "mixed"}
LEVELS = {"beginner", "intermediate", "advanced"}


def _me(db, user):
    profile = ensure_profile(db, user)
    pref = db.get(UserPreference, user.id)
    return {"user": user_out(user), "profile": profile_out(profile, user), "preferences": prefs_out(pref)}


@router.get("/me")
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _me(db, user)


@router.patch("/me")
def update_me(body: UserUpdateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.name is not None:
        if len(body.name.strip()) < 2:
            raise HTTPException(status_code=422, detail="Name must be at least 2 characters.")
        user.name = body.name.strip()[:100]
    if body.avatar_url is not None:
        if body.avatar_url and not body.avatar_url.startswith(("http://", "https://", "data:image/")):
            raise HTTPException(status_code=422, detail="Avatar URL must be an http(s) link.")
        user.avatar_url = body.avatar_url or None
    profile = ensure_profile(db, user)
    if body.bio is not None:
        profile.bio = body.bio.strip()
    db.commit()
    return _me(db, user)


@router.post("/onboarding")
def onboarding(body: OnboardingBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.learning_style not in STYLES:
        raise HTTPException(status_code=422, detail="Unknown learning style.")
    if body.knowledge_level not in LEVELS:
        raise HTTPException(status_code=422, detail="Unknown knowledge level.")
    for lang in (body.learning_language, body.ui_language, body.audio_language or body.learning_language):
        if lang not in LANGS:
            raise HTTPException(status_code=422, detail="Unsupported language. Choose English, Tamil, Hindi or German.")
    profile = ensure_profile(db, user)
    profile.interests = [str(i).strip()[:60] for i in body.interests if str(i).strip()][:20]
    profile.learning_goals = [str(g).strip()[:200] for g in body.learning_goals if str(g).strip()][:10]
    profile.learning_language = body.learning_language
    profile.ui_language = body.ui_language
    profile.audio_language = body.audio_language or body.learning_language
    profile.learning_style = body.learning_style
    profile.knowledge_level = body.knowledge_level
    profile.daily_goal_minutes = body.daily_goal_minutes
    profile.onboarding_completed = True
    # Mirror the daily goal into the normalized learning_goals table.
    db.execute(delete(LearningGoal).where(LearningGoal.user_id == user.id, LearningGoal.goal_type == "daily_minutes"))
    db.add(LearningGoal(user_id=user.id, title=f"Study {body.daily_goal_minutes} minutes every day",
                        goal_type="daily_minutes", target_value=body.daily_goal_minutes, is_active=True))
    db.commit()
    return _me(db, user)


@router.put("/preferences")
def update_preferences(body: PreferencesBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    pref = db.get(UserPreference, user.id)
    if body.learning_style is not None and body.learning_style not in STYLES:
        raise HTTPException(status_code=422, detail="Unknown learning style.")
    if body.knowledge_level is not None and body.knowledge_level not in LEVELS:
        raise HTTPException(status_code=422, detail="Unknown knowledge level.")
    for lang in (body.learning_language, body.ui_language, body.audio_language):
        if lang is not None and lang not in LANGS:
            raise HTTPException(status_code=422, detail="Unsupported language.")
    data = body.model_dump(exclude_unset=True)
    for field in ("daily_goal_minutes", "learning_language", "ui_language", "audio_language", "learning_style",
                  "knowledge_level", "weekly_goal_days"):
        if field in data and data[field] is not None:
            setattr(profile, field, data[field])
    if "daily_goal_minutes" in data and data["daily_goal_minutes"] is not None:
        db.execute(delete(LearningGoal).where(LearningGoal.user_id == user.id, LearningGoal.goal_type == "daily_minutes"))
        db.add(LearningGoal(user_id=user.id, title=f"Study {body.daily_goal_minutes} minutes every day",
                            goal_type="daily_minutes", target_value=body.daily_goal_minutes, is_active=True))
    for field in ("auto_download", "wifi_only_downloads", "precache_count", "reduced_motion", "email_reminders", "tts_voice"):
        if field in data and data[field] is not None:
            setattr(pref, field, data[field])
    db.commit()
    return _me(db, user)


@router.post("/change-password")
def change_password(body: ChangePasswordBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.password_hash:
        raise HTTPException(status_code=400, detail=f"This account uses {user.auth_provider} sign-in and has no password to change.")
    if not verify_password(body.current_password or "", user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return {"ok": True}


@router.get("/goals")
def list_goals(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goals = db.scalars(select(LearningGoal).where(LearningGoal.user_id == user.id, LearningGoal.is_active == True)
                       .order_by(LearningGoal.created_at.desc())).all()  # noqa: E712
    return [{"id": g.id, "title": g.title, "goal_type": g.goal_type, "target_value": g.target_value,
             "target_date": g.target_date, "is_active": g.is_active, "created_at": g.created_at.isoformat() + "Z"} for g in goals]


@router.post("/goals")
def add_goal(body: GoalBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.goal_type not in ("daily_minutes", "weekly_minutes", "lessons_per_week", "custom"):
        raise HTTPException(status_code=422, detail="Unknown goal type.")
    goal = LearningGoal(user_id=user.id, title=body.title.strip(), goal_type=body.goal_type,
                        target_value=body.target_value, target_date=body.target_date, is_active=True)
    db.add(goal)
    db.commit()
    return {"id": goal.id, "title": goal.title, "goal_type": goal.goal_type, "target_value": goal.target_value,
            "target_date": goal.target_date, "is_active": True, "created_at": goal.created_at.isoformat() + "Z"}


@router.delete("/goals/{goal_id}")
def delete_goal(goal_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = db.get(LearningGoal, goal_id)
    if not goal or goal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Goal not found.")
    db.delete(goal)
    db.commit()
    return {"ok": True}
