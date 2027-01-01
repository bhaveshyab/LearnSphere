from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import ensure_profile, get_current_user
from ..models import (
    ActionCompletion, ActivityLog, Course, Document, Flashcard, FlashcardDeck, GroupMember, LearningGoal, LearningProgress,
    Lesson, PersonalNote, PracticalAction, Profile, Quiz, QuizAttempt, ReviewSchedule, StudyGroup, User, UserPreference,
)
from ..serializers import attempt_out, course_brief, prefs_out, profile_out
from ..services.activity import compute_streak, local_today

router = APIRouter(prefix="/stats", tags=["stats"])


def _day_list(n: int) -> list[str]:
    today = datetime.now().date()
    return [(today - timedelta(days=i)).isoformat() for i in range(n - 1, -1, -1)]


def _owned_courses(db, user_id: str):
    return db.scalars(select(Course).where(Course.user_id == user_id).order_by(Course.updated_at.desc())).all()


@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    compute_streak(db, profile)
    pref = db.get(UserPreference, user.id)
    db.commit()
    today = local_today()
    days = _day_list(7)
    logs_week = db.scalars(select(ActivityLog).where(ActivityLog.user_id == user.id, ActivityLog.occurred_on.in_(days))).all()
    by_day = {d: {"date": d, "minutes": 0.0, "activities": 0} for d in days}
    for l in logs_week:
        if l.occurred_on in by_day:
            by_day[l.occurred_on]["minutes"] += l.minutes or 0
            by_day[l.occurred_on]["activities"] += 1
    weekly = list(by_day.values())
    for d in weekly:
        d["minutes"] = round(d["minutes"], 1)
    today_minutes = by_day.get(today, {}).get("minutes", 0.0)
    total_minutes = db.scalar(select(func.coalesce(func.sum(ActivityLog.minutes), 0.0)).where(ActivityLog.user_id == user.id)) or 0.0
    weekly_minutes = sum(d["minutes"] for d in weekly)
    active_days = sum(1 for d in weekly if d["minutes"] > 0 or d["activities"] > 0)
    now = datetime.utcnow()

    due_count = db.scalar(select(func.count()).select_from(Flashcard).join(ReviewSchedule, ReviewSchedule.flashcard_id == Flashcard.id)
                          .where(Flashcard.user_id == user.id, ReviewSchedule.due_at <= now)) or 0
    total_cards = db.scalar(select(func.count()).select_from(Flashcard).where(Flashcard.user_id == user.id)) or 0

    courses = _owned_courses(db, user.id)
    briefs = [course_brief(db, c, user.id) for c in courses if c.status in ("draft", "published") and len(c.lessons) > 0]
    in_progress = [c for c in briefs if not c["completed"] and c["total_lessons"] > 0]
    completed = [c for c in briefs if c["completed"]]

    # Recently opened lessons (real learning_progress rows)
    recent = []
    rows = db.scalars(select(LearningProgress)
                      .where(LearningProgress.user_id == user.id)
                      .order_by(LearningProgress.updated_at.desc()).limit(8)).all()
    for p in rows:
        lesson = db.get(Lesson, p.lesson_id)
        course = db.get(Course, p.course_id)
        if not lesson or not course or course.status not in ("draft", "published"):
            continue
        recent.append({"lesson_id": lesson.id, "lesson_title": lesson.title, "course_id": course.id, "course_title": course.title,
                       "emoji": course.emoji, "cover_color": course.cover_color, "progress_percent": p.progress_percent,
                       "status": p.status, "updated_at": p.updated_at.isoformat() + "Z"})
        if len(recent) >= 4:
            break

    # Next action recommended from real progress
    recommendation = None
    ordered_ids = [c["id"] for c in in_progress] + [c["id"] for c in briefs if c not in in_progress]
    for cid in ordered_ids:
        c = db.get(Course, cid)
        if not c:
            continue
        prog_map = {p.lesson_id: p for p in db.scalars(select(LearningProgress)
                                                       .where(LearningProgress.user_id == user.id,
                                                              LearningProgress.course_id == c.id)).all()}
        nxt = next((l for l in sorted(c.lessons, key=lambda l: l.position) if not (prog_map.get(l.id) and prog_map[l.id].status == "completed")), None)
        if nxt:
            recommendation = {"type": "lesson", "course_id": c.id, "course_title": c.title, "emoji": c.emoji,
                              "cover_color": c.cover_color, "lesson_id": nxt.id, "lesson_title": nxt.title,
                              "reason": "Continue where you left off" if prog_map.get(nxt.id) else "Start the next lesson in your library",
                              "estimated_minutes": nxt.estimated_minutes}
            break
    if not recommendation:
        curated = db.scalars(select(Course).where(Course.is_curated == True).order_by(Course.created_at)).all()  # noqa: E712
        saved_origins = {c.origin_course_id for c in courses if c.origin_course_id}
        pick = next((c for c in curated if c.id not in saved_origins), curated[0] if curated else None)
        if pick:
            recommendation = {"type": "discover", "course_id": pick.id, "course_title": pick.title, "emoji": pick.emoji,
                              "cover_color": pick.cover_color, "lesson_id": None, "lesson_title": None,
                              "reason": "A curated course picked for you" if not profile.interests else "Explore a curated starter course",
                              "estimated_minutes": pick.estimated_minutes}
    if not recommendation:
        recommendation = {"type": "import", "course_id": None, "course_title": None, "emoji": "📥", "lesson_id": None,
                          "lesson_title": None, "reason": "Import a PDF, video or notes to create your first course.",
                          "estimated_minutes": 0}

    # Suggested practical action not yet completed
    suggested_action = None
    actions = db.scalars(select(PracticalAction).join(Lesson, Lesson.id == PracticalAction.lesson_id)
                         .join(Course, Course.id == PracticalAction.course_id).where(Course.user_id == user.id)).all()
    done_actions = set(db.scalars(select(ActionCompletion.action_id).where(ActionCompletion.user_id == user.id)).all())
    pending_actions = [a for a in actions if a.id not in done_actions]
    if pending_actions and recommendation.get("lesson_id"):
        pending_actions.sort(key=lambda a: 0 if a.lesson_id == recommendation["lesson_id"] else 1)
    if pending_actions:
        a = pending_actions[0]
        lesson = db.get(Lesson, a.lesson_id)
        suggested_action = {"action_id": a.id, "title": a.title, "description": a.description, "lesson_id": a.lesson_id,
                            "lesson_title": lesson.title if lesson else "", "course_id": a.course_id}

    ready_docs = db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user.id, Document.status == "ready")) or 0
    failed_docs = db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user.id, Document.status == "failed")) or 0
    return {
        "greeting_name": user.name, "profile": profile_out(profile, user), "preferences": prefs_out(pref),
        "today": today, "today_minutes": round(today_minutes, 1), "daily_goal_minutes": profile.daily_goal_minutes,
        "daily_goal_percent": min(100, round(100 * today_minutes / profile.daily_goal_minutes)) if profile.daily_goal_minutes else 0,
        "total_minutes": round(total_minutes, 1), "streak": profile.streak_count or 0, "longest_streak": profile.longest_streak or 0,
        "weekly_minutes": round(weekly_minutes, 1), "weekly_goal_days": profile.weekly_goal_days, "active_days_this_week": active_days,
        "weekly": weekly, "in_progress_courses": in_progress[:4], "recent_lessons": recent,
        "recommendation": recommendation, "flashcards_due": due_count, "flashcards_total": total_cards,
        "suggested_action": suggested_action, "completed_courses": len(completed), "total_courses": len(briefs),
        "ready_documents": ready_docs, "failed_documents": failed_docs,
    }


@router.get("/profile")
def profile_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = ensure_profile(db, user)
    compute_streak(db, profile)
    pref = db.get(UserPreference, user.id)
    db.commit()
    logs = db.scalars(select(ActivityLog).where(ActivityLog.user_id == user.id)).all()
    total_minutes = sum(l.minutes or 0 for l in logs)
    now = datetime.utcnow()

    courses = _owned_courses(db, user.id)
    briefs = [course_brief(db, c, user.id) for c in courses if c.status in ("draft", "published")]
    # Subject-wise progress
    subjects_map = {}
    for c in courses:
        if c.status not in ("draft", "published") or not len(c.lessons):
            continue
        b = next((x for x in briefs if x["id"] == c.id), None)
        if not b:
            continue
        cat = c.category or "General"
        s = subjects_map.setdefault(cat, {"subject": cat, "courses": 0, "progress_sum": 0, "completed": 0})
        s["courses"] += 1
        s["progress_sum"] += b["progress_percent"]
        s["completed"] += 1 if b["completed"] else 0
    subjects = [{"subject": s["subject"], "courses": s["courses"], "completed": s["completed"],
                 "progress_percent": round(s["progress_sum"] / s["courses"]) if s["courses"] else 0}
                for s in sorted(subjects_map.values(), key=lambda s: -s["progress_sum"])]

    attempts = db.scalars(select(QuizAttempt).where(QuizAttempt.user_id == user.id).order_by(QuizAttempt.created_at.desc())).all()
    attempt_dicts = []
    for a in attempts[:20]:
        d = attempt_out(a)
        q = db.get(Quiz, a.quiz_id)
        d["quiz_title"] = q.title if q else "Quiz"
        c = db.get(Course, q.course_id) if q and q.course_id else None
        d["course_title"] = c.title if c else None
        attempt_dicts.append(d)
    avg_quiz = round(sum(attempt_out(a)["percent"] for a in attempts) / len(attempts), 1) if attempts else 0
    best_quiz = max([attempt_out(a)["percent"] for a in attempts] or [0])

    cards = db.scalars(select(Flashcard).where(Flashcard.user_id == user.id)).all()
    scheds = db.scalars(select(ReviewSchedule).where(ReviewSchedule.user_id == user.id)).all()
    due_cards = sum(1 for s in scheds if s.due_at <= now)
    avg_mastery = round(100 * sum((s.mastery or 0) for s in scheds) / (len(cards) * 5), 1) if cards else 0
    reviews = sum(1 for l in logs if l.activity_type == "review")

    days30 = _day_list(30)
    day30 = {d: {"date": d, "minutes": 0.0, "activities": 0} for d in days30}
    for l in logs:
        if l.occurred_on in day30:
            day30[l.occurred_on]["minutes"] += l.minutes or 0
            day30[l.occurred_on]["activities"] += 1
    monthly = [{"date": d, "minutes": round(v["minutes"], 1), "activities": v["activities"]} for d, v in day30.items()]
    days7 = _day_list(7)
    day7 = {d: {"date": d, "minutes": 0.0, "activities": 0} for d in days7}
    for l in logs:
        if l.occurred_on in day7:
            day7[l.occurred_on]["minutes"] += l.minutes or 0
            day7[l.occurred_on]["activities"] += 1
    weekly = [{"date": d, "minutes": round(v["minutes"], 1), "activities": v["activities"]} for d, v in day7.items()]

    breakdown = defaultdict(lambda: {"minutes": 0.0, "count": 0})
    for l in logs:
        breakdown[l.activity_type]["minutes"] += l.minutes or 0
        breakdown[l.activity_type]["count"] += 1
    labels = {"lesson": "Lessons & audio", "quiz": "Quizzes", "review": "Flashcard review", "action": "Practical actions"}
    activity_breakdown = [{"type": k, "label": labels.get(k, k), "minutes": round(v["minutes"], 1), "count": v["count"]}
                          for k, v in breakdown.items()]

    history = []
    for l in sorted(logs, key=lambda x: x.created_at, reverse=True)[:20]:
        title = ""
        if l.activity_type == "lesson" and l.ref_id:
            lesson = db.get(Lesson, l.ref_id)
            title = lesson.title if lesson else "Lesson"
        elif l.activity_type == "quiz" and l.ref_id:
            q = db.get(Quiz, l.ref_id)
            title = q.title if q else "Quiz"
        elif l.activity_type == "review" and l.ref_id:
            c = db.get(Flashcard, l.ref_id)
            title = (c.concept or c.front[:50]) if c else "Flashcard review"
        elif l.activity_type == "action" and l.ref_id:
            a = db.get(PracticalAction, l.ref_id)
            title = a.title if a else "Practical action"
        history.append({"id": l.id, "type": l.activity_type, "label": labels.get(l.activity_type, l.activity_type),
                        "title": title, "minutes": round(l.minutes or 0, 1), "date": l.occurred_on,
                        "created_at": l.created_at.isoformat() + "Z"})

    goals = db.scalars(select(LearningGoal).where(LearningGoal.user_id == user.id, LearningGoal.is_active == True)  # noqa: E712
                       .order_by(LearningGoal.created_at.desc())).all()
    groups_count = db.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.user_id == user.id)) or 0
    return {
        "profile": profile_out(profile, user), "preferences": prefs_out(pref),
        "total_minutes": round(total_minutes, 1), "total_hours": round(total_minutes / 60.0, 1),
        "streak": profile.streak_count or 0, "longest_streak": profile.longest_streak or 0,
        "courses_total": len(briefs), "courses_completed": sum(1 for b in briefs if b["completed"]),
        "quizzes_taken": len(attempts), "quiz_average": avg_quiz, "quiz_best": best_quiz, "recent_attempts": attempt_dicts,
        "flashcards_total": len(cards), "flashcards_due": due_cards, "flashcard_mastery": avg_mastery, "reviews_total": reviews,
        "subject_progress": subjects, "weekly": weekly, "monthly": monthly, "activity_breakdown": activity_breakdown,
        "history": history, "goals": [{"id": g.id, "title": g.title, "goal_type": g.goal_type, "target_value": g.target_value,
                                       "target_date": g.target_date} for g in goals],
        "documents_count": db.scalar(select(func.count()).select_from(Document).where(Document.user_id == user.id)) or 0,
        "notes_count": db.scalar(select(func.count()).select_from(PersonalNote).where(PersonalNote.user_id == user.id)) or 0,
        "decks_count": db.scalar(select(func.count()).select_from(FlashcardDeck).where(FlashcardDeck.user_id == user.id)) or 0,
        "groups_count": groups_count,
        "languages": {"learning": profile.learning_language, "ui": profile.ui_language, "audio": profile.audio_language},
    }
