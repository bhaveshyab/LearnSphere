from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import (
    ActivityLog, Course, FlashcardDeck, GroupMember, GroupNote, Profile, Quiz, SharedCourse, StudyChallenge,
    StudyGroup, User,
)
from ..schemas import ChallengeBody, GroupCreateBody, GroupJoinBody, GroupNoteBody, ShareCourseBody
from ..serializers import course_brief, profile_out
from ..security import make_invite_code

router = APIRouter(prefix="/groups", tags=["groups"])


def _get_group(db, group_id: str) -> StudyGroup:
    g = db.get(StudyGroup, group_id)
    if not g:
        raise HTTPException(status_code=404, detail="Study group not found.")
    return g


def _membership(db, group_id: str, user_id: str) -> GroupMember | None:
    return db.scalar(select(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id))


def _member_group(db, group_id: str, user: User) -> tuple[StudyGroup, GroupMember]:
    g = _get_group(db, group_id)
    m = _membership(db, g.id, user.id)
    if not m:
        raise HTTPException(status_code=403, detail="Join this study group to see its content.")
    return g, m


def _streak_from_dates(dates: set[str]) -> int:
    if not dates:
        return 0
    today = datetime.now().date()
    cursor = today if today.isoformat() in dates else today - timedelta(days=1)
    count = 0
    while cursor.isoformat() in dates:
        count += 1
        cursor -= timedelta(days=1)
    return count


def _group_streak(db, member_ids: list[str]) -> int:
    if not member_ids:
        return 0
    dates = set(db.scalars(select(ActivityLog.occurred_on).where(ActivityLog.user_id.in_(member_ids)).distinct()).all())
    return _streak_from_dates(dates)


def _group_summary(db, g: StudyGroup, user: User, membership: GroupMember | None = None) -> dict:
    members = db.scalars(select(GroupMember).where(GroupMember.group_id == g.id)).all()
    owner = db.get(User, g.owner_id)
    return {"id": g.id, "name": g.name, "description": g.description or "", "subject": g.subject,
            "invite_code": g.invite_code, "is_private": bool(g.is_private), "owner_id": g.owner_id,
            "owner_name": owner.name if owner else "Learner", "role": (membership.role if membership else None),
            "member_count": len(members), "shared_count": db.scalar(select(func.count()).select_from(SharedCourse).where(SharedCourse.group_id == g.id)) or 0,
            "group_streak": _group_streak(db, [m.user_id for m in members]),
            "created_at": g.created_at.isoformat() + "Z"}


@router.get("")
def list_groups(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (db.execute(select(StudyGroup, GroupMember).join(GroupMember, GroupMember.group_id == StudyGroup.id)
                       .where(GroupMember.user_id == user.id).order_by(StudyGroup.created_at.desc())).all())
    groups = []
    for g, m in rows:
        data = _group_summary(db, g, user, m)
        data["shared_courses"] = [{"id": s.course_id, "title": c.title, "emoji": c.emoji, "cover_color": c.cover_color}
                                  for s, c in db.execute(select(SharedCourse, Course).join(Course, Course.id == SharedCourse.course_id)
                                                         .where(SharedCourse.group_id == g.id).order_by(SharedCourse.created_at.desc()).limit(4)).all()]
        groups.append(data)
    return {"groups": groups}


@router.post("", status_code=201)
def create_group(body: GroupCreateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    code = make_invite_code()
    while db.scalar(select(StudyGroup.id).where(StudyGroup.invite_code == code)):
        code = make_invite_code()
    g = StudyGroup(owner_id=user.id, name=body.name.strip()[:120], description=body.description.strip()[:1000],
                   subject=body.subject.strip()[:80] or "General", invite_code=code, is_private=body.is_private)
    db.add(g)
    db.flush()
    m = GroupMember(group_id=g.id, user_id=user.id, role="owner")
    db.add(m)
    db.commit()
    return _group_summary(db, g, user, m)


@router.post("/join")
def join_group(body: GroupJoinBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    code = body.invite_code.strip().upper()
    g = db.scalar(select(StudyGroup).where(StudyGroup.invite_code == code))
    if not g:
        raise HTTPException(status_code=404, detail="No study group uses this invite code.")
    m = _membership(db, g.id, user.id)
    if not m:
        count = db.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.group_id == g.id)) or 0
        if count >= 50:
            raise HTTPException(status_code=409, detail="This group is full (50 members).")
        m = GroupMember(group_id=g.id, user_id=user.id, role="member")
        db.add(m)
        db.commit()
        db.refresh(m)
    return _group_summary(db, g, user, m)


@router.get("/{group_id}")
def group_detail(group_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, me = _member_group(db, group_id, user)
    data = _group_summary(db, g, user, me)
    now = datetime.utcnow()
    week_start = (datetime.now() - timedelta(days=datetime.now().weekday())).strftime("%Y-%m-%d")
    member_rows = db.scalars(select(GroupMember).where(GroupMember.group_id == g.id).order_by(GroupMember.joined_at)).all()
    members = []
    for m in member_rows:
        u = db.get(User, m.user_id)
        p = db.get(Profile, m.user_id)
        mins = db.scalar(select(func.coalesce(func.sum(ActivityLog.minutes), 0.0)).where(
            ActivityLog.user_id == m.user_id, ActivityLog.occurred_on >= week_start)) or 0.0
        lessons_done = db.scalar(select(func.count()).select_from(ActivityLog).where(
            ActivityLog.user_id == m.user_id, ActivityLog.activity_type == "lesson",
            ActivityLog.occurred_on >= week_start)) or 0
        cards = db.scalar(select(func.count()).select_from(ActivityLog).where(
            ActivityLog.user_id == m.user_id, ActivityLog.activity_type == "review",
            ActivityLog.occurred_on >= week_start)) or 0
        members.append({"user_id": m.user_id, "name": u.name if u else "Learner", "avatar_url": u.avatar_url if u else None,
                        "role": m.role, "joined_at": m.joined_at.isoformat() + "Z", "streak": p.streak_count if p else 0,
                        "minutes_this_week": round(mins, 1), "lessons_this_week": lessons_done, "cards_this_week": cards})
    data["members"] = members
    data["can_manage"] = g.owner_id == user.id

    shared = []
    for s, c in db.execute(select(SharedCourse, Course).join(Course, Course.id == SharedCourse.course_id)
                           .where(SharedCourse.group_id == g.id).order_by(SharedCourse.created_at.desc())).all():
        sharer = db.get(User, s.shared_by)
        quiz = db.scalar(select(Quiz).where(Quiz.course_id == c.id, Quiz.user_id == c.user_id))
        deck = db.scalar(select(FlashcardDeck).where(FlashcardDeck.course_id == c.id, FlashcardDeck.user_id == c.user_id))
        shared.append({"share_id": s.id, "course": course_brief(db, c, user.id), "shared_by": s.shared_by,
                       "shared_by_name": sharer.name if sharer else "Member", "shared_at": s.created_at.isoformat() + "Z",
                       "quiz_id": quiz.id if quiz else None, "deck_id": deck.id if deck and c.user_id == user.id else None,
                       "can_unshare": s.shared_by == user.id or g.owner_id == user.id})
    data["shared_courses"] = shared

    notes = []
    for n in db.scalars(select(GroupNote).where(GroupNote.group_id == g.id).order_by(GroupNote.updated_at.desc())).all():
        author = db.get(User, n.user_id)
        notes.append({"id": n.id, "title": n.title, "content": n.content or "", "author_id": n.user_id,
                      "author_name": author.name if author else "Member", "is_mine": n.user_id == user.id,
                      "can_delete": n.user_id == user.id or g.owner_id == user.id,
                      "created_at": n.created_at.isoformat() + "Z", "updated_at": n.updated_at.isoformat() + "Z"})
    data["notes"] = notes

    challenges = []
    member_ids = [m["user_id"] for m in members]
    for ch in db.scalars(select(StudyChallenge).where(StudyChallenge.group_id == g.id).order_by(StudyChallenge.created_at.desc())).all():
        creator = db.get(User, ch.created_by)
        participants = []
        for m in members:
            # Progress since the challenge started (or since the member joined, whichever is later).
            try:
                joined_at = datetime.fromisoformat(m["joined_at"].replace("Z", ""))
            except Exception:
                joined_at = ch.created_at
            start = max(ch.created_at, joined_at)
            stmt = select(ActivityLog).where(ActivityLog.user_id == m["user_id"], ActivityLog.created_at >= start)
            if ch.due_date:
                try:
                    end = datetime.fromisoformat(ch.due_date + "T23:59:59")
                    stmt = stmt.where(ActivityLog.created_at <= end)
                except Exception:
                    pass
            logs = db.scalars(stmt).all()
            if ch.target_type == "minutes":
                prog = sum(l.minutes or 0 for l in logs)
            elif ch.target_type == "lessons":
                prog = len({l.ref_id for l in logs if l.activity_type == "lesson"})
            elif ch.target_type == "cards":
                prog = len({l.ref_id for l in logs if l.activity_type == "review"})
            else:
                prog = len({l.ref_id for l in logs if l.activity_type == "quiz"})
            prog = int(round(prog))
            pct = min(100, round(100 * prog / ch.target_count)) if ch.target_count else 0
            participants.append({"user_id": m["user_id"], "name": m["name"], "progress": prog,
                                 "completed": prog >= ch.target_count, "percent": pct})
        mine = next((p for p in participants if p["user_id"] == user.id), {"progress": 0, "percent": 0, "completed": False})
        challenges.append({"id": ch.id, "title": ch.title, "description": ch.description or "", "target_type": ch.target_type,
                           "target_count": ch.target_count, "due_date": ch.due_date, "created_by_name": creator.name if creator else "Member",
                           "can_delete": ch.created_by == user.id or g.owner_id == user.id, "my_progress": mine["progress"],
                           "my_percent": mine["percent"], "my_completed": mine["completed"], "participants": participants,
                           "created_at": ch.created_at.isoformat() + "Z"})
    data["challenges"] = challenges
    return data


@router.patch("/{group_id}")
def update_group(group_id: str, body: GroupCreateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = _get_group(db, group_id)
    if g.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the group owner can edit this group.")
    g.name = body.name.strip()[:120]
    g.description = body.description.strip()[:1000]
    g.subject = body.subject.strip()[:80] or "General"
    g.is_private = body.is_private
    db.commit()
    return _group_summary(db, g, user, _membership(db, g.id, user.id))


@router.post("/{group_id}/rotate-invite")
def rotate_invite(group_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = _get_group(db, group_id)
    if g.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the group owner can change the invite code.")
    code = make_invite_code()
    while db.scalar(select(StudyGroup.id).where(StudyGroup.invite_code == code)):
        code = make_invite_code()
    g.invite_code = code
    db.commit()
    return {"invite_code": g.invite_code}


@router.delete("/{group_id}")
def delete_group(group_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = _get_group(db, group_id)
    if g.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the group owner can delete this group.")
    db.delete(g)
    db.commit()
    return {"ok": True}


@router.post("/{group_id}/leave")
def leave_group(group_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, m = _member_group(db, group_id, user)
    if g.owner_id == user.id:
        raise HTTPException(status_code=400, detail="The owner cannot leave. Delete the group instead.")
    db.delete(m)
    db.commit()
    return {"ok": True}


@router.post("/{group_id}/courses", status_code=201)
def share_course(group_id: str, body: ShareCourseBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, _ = _member_group(db, group_id, user)
    course = db.get(Course, body.course_id)
    if not course or course.user_id != user.id:
        raise HTTPException(status_code=404, detail="You can only share courses from your own library.")
    if course.status in ("generating", "failed"):
        raise HTTPException(status_code=409, detail="Finish generating this course before sharing it.")
    existing = db.scalar(select(SharedCourse).where(SharedCourse.group_id == g.id, SharedCourse.course_id == course.id))
    if existing:
        raise HTTPException(status_code=409, detail="This course is already shared with the group.")
    sc = SharedCourse(group_id=g.id, course_id=course.id, shared_by=user.id)
    db.add(sc)
    db.commit()
    return {"ok": True, "share_id": sc.id, "course_id": course.id}


@router.delete("/{group_id}/courses/{share_id}")
def unshare_course(group_id: str, share_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, _ = _member_group(db, group_id, user)
    sc = db.get(SharedCourse, share_id)
    if not sc or sc.group_id != g.id:
        raise HTTPException(status_code=404, detail="Shared course not found.")
    if sc.shared_by != user.id and g.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the member who shared it or the group owner can remove it.")
    db.delete(sc)
    db.commit()
    return {"ok": True}


@router.post("/{group_id}/notes", status_code=201)
def add_group_note(group_id: str, body: GroupNoteBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, _ = _member_group(db, group_id, user)
    n = GroupNote(group_id=g.id, user_id=user.id, title=body.title.strip()[:300], content=body.content)
    db.add(n)
    db.commit()
    db.refresh(n)
    return {"id": n.id, "title": n.title, "content": n.content, "author_id": n.user_id, "author_name": user.name,
            "is_mine": True, "can_delete": True, "created_at": n.created_at.isoformat() + "Z",
            "updated_at": n.updated_at.isoformat() + "Z"}


@router.patch("/{group_id}/notes/{note_id}")
def update_group_note(group_id: str, note_id: str, body: GroupNoteBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, _ = _member_group(db, group_id, user)
    n = db.get(GroupNote, note_id)
    if not n or n.group_id != g.id:
        raise HTTPException(status_code=404, detail="Note not found.")
    if not body.title.strip():
        raise HTTPException(status_code=422, detail="Title cannot be empty.")
    n.title = body.title.strip()[:300]
    n.content = body.content
    n.updated_at = datetime.utcnow()
    db.commit()
    return {"ok": True, "updated_at": n.updated_at.isoformat() + "Z"}


@router.delete("/{group_id}/notes/{note_id}")
def delete_group_note(group_id: str, note_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, _ = _member_group(db, group_id, user)
    n = db.get(GroupNote, note_id)
    if not n or n.group_id != g.id:
        raise HTTPException(status_code=404, detail="Note not found.")
    if n.user_id != user.id and g.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the author or the group owner can delete this note.")
    db.delete(n)
    db.commit()
    return {"ok": True}


@router.post("/{group_id}/challenges", status_code=201)
def add_challenge(group_id: str, body: ChallengeBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, _ = _member_group(db, group_id, user)
    if body.target_type not in ("minutes", "lessons", "cards", "quizzes"):
        raise HTTPException(status_code=422, detail="Target type must be minutes, lessons, cards or quizzes.")
    if body.due_date:
        try:
            datetime.fromisoformat(body.due_date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Due date must be YYYY-MM-DD.") from exc
    ch = StudyChallenge(group_id=g.id, created_by=user.id, title=body.title.strip()[:240], description=body.description.strip(),
                        target_type=body.target_type, target_count=body.target_count, due_date=body.due_date)
    db.add(ch)
    db.commit()
    db.refresh(ch)
    return {"id": ch.id, "title": ch.title, "description": ch.description, "target_type": ch.target_type,
            "target_count": ch.target_count, "due_date": ch.due_date, "created_at": ch.created_at.isoformat() + "Z"}


@router.delete("/{group_id}/challenges/{challenge_id}")
def delete_challenge(group_id: str, challenge_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g, _ = _member_group(db, group_id, user)
    ch = db.get(StudyChallenge, challenge_id)
    if not ch or ch.group_id != g.id:
        raise HTTPException(status_code=404, detail="Challenge not found.")
    if ch.created_by != user.id and g.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the creator or group owner can delete this challenge.")
    db.delete(ch)
    db.commit()
    return {"ok": True}
