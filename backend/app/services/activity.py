from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from ..models import ActivityLog, Profile


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def local_today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def compute_streak(db, profile: Profile) -> int:
    dates = set(db.scalars(select(ActivityLog.occurred_on).where(ActivityLog.user_id == profile.user_id)).all())
    if not dates:
        profile.streak_count = 0
        return 0
    today = datetime.now().date()
    cursor = today if today.isoformat() in dates else today - timedelta(days=1)
    count = 0
    while cursor.isoformat() in dates:
        count += 1
        cursor -= timedelta(days=1)
    profile.streak_count = count
    profile.longest_streak = max(profile.longest_streak or 0, count)
    return count


def log_activity(db, user_id: str, activity_type: str, minutes: float = 0.0, ref_id: str | None = None) -> ActivityLog:
    minutes = max(0.0, min(600.0, float(minutes or 0)))
    today = local_today()
    entry = ActivityLog(user_id=user_id, activity_type=activity_type, ref_id=ref_id,
                        minutes=round(minutes, 3), occurred_on=today, created_at=utcnow())
    db.add(entry)
    profile = db.get(Profile, user_id)
    if profile:
        profile.last_active_date = today
        compute_streak(db, profile)
    return entry
