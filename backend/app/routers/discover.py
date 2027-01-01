from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ensure_profile, get_current_user
from ..models import Course, User
from ..serializers import course_brief

router = APIRouter(prefix="/discover", tags=["discover"])


@router.get("")
def discover(q: str | None = None, category: str | None = None, sort: str = "recommended", limit: int = 60,
             user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Course).where(or_(Course.is_curated == True,  # noqa: E712
                                    (Course.is_public == True) & (Course.status == "published")))  # noqa: E712
    if q and q.strip():
        like = f"%{q.strip()[:100]}%"
        stmt = stmt.where(or_(Course.title.ilike(like), Course.description.ilike(like), Course.category.ilike(like)))
    if category and category != "All":
        stmt = stmt.where(Course.category == category)
    rows = db.scalars(stmt.order_by(Course.created_at.desc()).limit(300)).all()
    profile = ensure_profile(db, user)
    interests = [str(i).lower() for i in profile.interests or []]
    items = []
    for c in rows:
        data = course_brief(db, c, user.id, for_discover=True)
        data["learners"] = db.scalar(select(func.count()).select_from(Course).where(Course.origin_course_id == c.id)) or 0
        hay = " ".join([c.title, c.category or "", " ".join(c.tags or []), c.description or ""]).lower()
        data["match_score"] = sum(1 for i in interests if i and (i in hay or any(tok in hay for tok in i.split() if len(tok) > 3)))
        items.append(data)
    if sort == "popular":
        items.sort(key=lambda x: (-x["learners"], -x["match_score"], x["title"]))
    elif sort == "newest":
        items.sort(key=lambda x: x["created_at"] or "", reverse=True)
    elif sort == "short":
        items.sort(key=lambda x: (x["estimated_minutes"] or 0, x["title"]))
    else:
        items.sort(key=lambda x: (not x["is_curated"], -x["match_score"], -x["learners"], x["title"]))
    all_cats = db.scalars(select(Course.category).where(or_(Course.is_curated == True,  # noqa: E712
                                                            (Course.is_public == True) & (Course.status == "published")))  # noqa: E712
                           .distinct()).all()
    recommended = [i for i in items if i["match_score"] > 0 and not i["saved"]][:3]
    if not recommended:
        recommended = [i for i in items if not i["saved"] and i["is_curated"]][:3]
    return {"courses": items[: max(1, min(120, limit))], "total": len(items),
            "categories": ["All"] + sorted([c for c in all_cats if c]),
            "recommended_ids": [r["id"] for r in recommended],
            "interests": profile.interests or []}
