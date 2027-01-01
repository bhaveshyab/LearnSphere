"""JSON serializers shared by routers."""
from datetime import datetime

from sqlalchemy import func, select

from .config import settings
from .models import (
    ActionCompletion, AudioAsset, Bookmark, Chapter, Course, Document, Flashcard, FlashcardDeck, LearningProgress, Lesson,
    PersonalNote, PracticalAction, Profile, Quiz, QuizAttempt, ReviewSchedule, User, UserPreference, SharedCourse,
)


def iso(dt):
    if not dt:
        return None
    if isinstance(dt, datetime):
        return dt.isoformat() + ("Z" if dt.tzinfo is None else "")
    return str(dt)


def user_out(user: User) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "avatar_url": user.avatar_url,
            "auth_provider": user.auth_provider, "created_at": iso(user.created_at)}


def profile_out(profile: Profile, user: User | None = None) -> dict:
    data = {
        "user_id": profile.user_id, "bio": profile.bio or "", "onboarding_completed": bool(profile.onboarding_completed),
        "interests": profile.interests or [], "learning_goals": profile.learning_goals or [],
        "learning_style": profile.learning_style, "knowledge_level": profile.knowledge_level,
        "daily_goal_minutes": profile.daily_goal_minutes, "learning_language": profile.learning_language,
        "ui_language": profile.ui_language, "audio_language": profile.audio_language,
        "streak_count": profile.streak_count or 0, "longest_streak": profile.longest_streak or 0,
        "last_active_date": profile.last_active_date, "weekly_goal_days": profile.weekly_goal_days,
    }
    if user:
        data.update({"name": user.name, "email": user.email, "avatar_url": user.avatar_url,
                     "auth_provider": user.auth_provider, "created_at": iso(user.created_at)})
    return data


def prefs_out(pref: UserPreference) -> dict:
    return {
        "auto_download": bool(pref.auto_download), "wifi_only_downloads": bool(pref.wifi_only_downloads),
        "precache_count": pref.precache_count, "reduced_motion": bool(pref.reduced_motion),
        "email_reminders": bool(pref.email_reminders), "tts_voice": pref.tts_voice or "",
    }


def doc_out(doc, *, include_preview: bool = False) -> dict:
    data = {
        "id": doc.id, "title": doc.title, "original_name": doc.original_name, "file_type": doc.file_type,
        "source_url": doc.source_url, "folder_id": doc.folder_id, "size_bytes": doc.size_bytes or 0,
        "status": doc.status, "progress": doc.progress or 0, "error": doc.error,
        "char_count": doc.char_count or 0, "page_count": doc.page_count or 0, "chunk_count": doc.chunk_count or 0,
        "language": doc.language, "created_at": iso(doc.created_at), "updated_at": iso(doc.updated_at),
    }
    if include_preview:
        data["preview"] = (doc.extracted_text or "")[:4000]
    return data


def citation_public(c: dict) -> dict:
    return {"chunk_id": c.get("chunk_id"), "document_id": c.get("document_id"), "label": c.get("label") or "Source",
            "quote": c.get("quote") or "", "locator": c.get("locator") or {}}


def _course_progress(db, course, user_id: str | None) -> dict:
    total_lessons = len(course.lessons)
    completed = 0
    percent = 0
    if user_id and total_lessons:
        rows = db.scalars(select(LearningProgress).where(LearningProgress.user_id == user_id,
                                                         LearningProgress.course_id == course.id)).all()
        completed = sum(1 for r in rows if r.status == "completed")
        percent = round(sum(r.progress_percent or (100 if r.status == "completed" else 0) for r in rows) / total_lessons)
    return {"total_lessons": total_lessons, "completed_lessons": completed, "progress_percent": min(100, percent),
            "completed": bool(total_lessons and completed >= total_lessons)}


def course_brief(db, course: Course, user_id: str | None = None, *, for_discover: bool = False) -> dict:
    prog = _course_progress(db, course, user_id)
    quiz = db.scalar(select(Quiz).where(Quiz.course_id == course.id, Quiz.user_id == (course.user_id or "")))
    if course.is_curated:
        quiz = None
    deck = db.scalar(select(FlashcardDeck).where(FlashcardDeck.course_id == course.id, FlashcardDeck.user_id == (course.user_id or "")))
    if course.is_curated:
        deck = None
    data = {
        "id": course.id, "user_id": course.user_id, "document_id": course.document_id,
        "origin_course_id": course.origin_course_id,
        "title": course.title, "description": course.description or "", "objective": course.objective or "",
        "difficulty": course.difficulty, "language": course.language, "status": course.status,
        "progress": course.progress or 0, "generation_error": course.generation_error,
        "mode": course.mode, "generation_note": course.generation_note, "is_public": bool(course.is_public),
        "is_curated": bool(course.is_curated), "cover_color": course.cover_color, "emoji": course.emoji,
        "category": course.category or "General", "tags": course.tags or [], "objectives": course.objectives or [],
        "estimated_minutes": course.estimated_minutes or 0, "created_at": iso(course.created_at),
        "updated_at": iso(course.updated_at), **prog,
    }
    if quiz:
        data["quiz_id"] = quiz.id
    if deck:
        data["deck_id"] = deck.id
    if for_discover:
        owner = db.get(User, course.user_id) if course.user_id else None
        data["author"] = owner.name if owner else "LearnSphere Editors"
        saved = None
        if user_id:
            saved = db.scalar(select(Course.id).where(Course.user_id == user_id, Course.origin_course_id == course.id))
        data["saved"] = bool(saved)
        data["saved_course_id"] = saved
        if not course.is_curated:
            data["chapter_count"] = len(course.chapters)
    return data


def lesson_out(db, lesson: Lesson, user_id: str | None, *, include_progress: bool = True) -> dict:
    chapter = db.get(Chapter, lesson.chapter_id) if lesson.chapter_id else None
    data = {
        "id": lesson.id, "course_id": lesson.course_id, "chapter_id": lesson.chapter_id,
        "chapter_title": chapter.title if chapter else None, "title": lesson.title, "position": lesson.position,
        "summary": lesson.summary or "", "content": lesson.content or {}, "estimated_minutes": lesson.estimated_minutes,
        "status": lesson.status, "mode": lesson.mode, "language": lesson.language,
        "generation_note": lesson.generation_note, "created_at": iso(lesson.created_at), "updated_at": iso(lesson.updated_at),
    }
    if include_progress and user_id:
        prog = db.scalar(select(LearningProgress).where(LearningProgress.user_id == user_id, LearningProgress.lesson_id == lesson.id))
        data["progress"] = {"status": prog.status if prog else "not_started",
                            "progress_percent": prog.progress_percent if prog else 0,
                            "seconds_spent": prog.seconds_spent if prog else 0,
                            "last_position": prog.last_position if prog else 0,
                            "completed_at": iso(prog.completed_at) if prog else None}
    return data


def course_detail(db, course: Course, user_id: str | None, *, can_edit: bool = False) -> dict:
    data = course_brief(db, course, user_id)
    data.update({"overview": course.overview or "", "lesson_duration": course.lesson_duration,
                 "learning_format": course.learning_format, "explanation_depth": course.explanation_depth,
                 "document_ids": course.document_ids or ([course.document_id] if course.document_id else []),
                 "can_edit": can_edit})
    lessons = sorted(course.lessons, key=lambda l: l.position)
    data["chapters"] = [
        {"id": ch.id, "course_id": ch.course_id, "title": ch.title, "summary": ch.summary or "", "position": ch.position,
         "lessons": [lesson_out(db, l, user_id) for l in lessons if l.chapter_id == ch.id]}
        for ch in sorted(course.chapters, key=lambda c: c.position)
    ]
    data["lessons"] = [lesson_out(db, l, user_id) for l in lessons]
    data["unassigned_lessons"] = [lesson_out(db, l, user_id) for l in lessons if not l.chapter_id]
    if can_edit:
        doc_ids = course.document_ids or ([course.document_id] if course.document_id else [])
        data["documents"] = [doc_out(d) for d in db.scalars(
            select(Document).where(Document.id.in_(doc_ids), Document.user_id == user_id)
        ).all()] if doc_ids and user_id else []
    return data


def attempt_out(a: QuizAttempt) -> dict:
    pct = round(100 * (a.score or 0) / a.max_score, 1) if a.max_score else (round(100 * a.correct_count / a.total, 1) if a.total else 0)
    return {"id": a.id, "quiz_id": a.quiz_id, "score": a.score, "max_score": a.max_score, "percent": pct,
            "correct_count": a.correct_count, "total": a.total, "weak_concepts": a.weak_concepts or [],
            "duration_seconds": a.duration_seconds, "created_at": iso(a.created_at)}


def quiz_brief(db, quiz: Quiz) -> dict:
    attempts = db.scalars(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id, QuizAttempt.user_id == quiz.user_id)
                           .order_by(QuizAttempt.created_at.desc())).all()
    return {"id": quiz.id, "user_id": quiz.user_id, "course_id": quiz.course_id, "lesson_id": quiz.lesson_id,
            "document_id": quiz.document_id, "title": quiz.title, "difficulty": quiz.difficulty, "mode": quiz.mode,
            "question_count": len(quiz.questions), "created_at": iso(quiz.created_at),
            "attempts": [attempt_out(a) for a in attempts[:10]],
            "best_percent": max([round(100 * (a.score or 0) / a.max_score, 1) for a in attempts if a.max_score] or [0]),
            "last_percent": round(100 * (attempts[0].score or 0) / attempts[0].max_score, 1) if attempts and attempts[0].max_score else 0}


def quiz_out(db, quiz: Quiz, *, include_answers: bool = False, for_user_id: str | None = None) -> dict:
    data = quiz_brief(db, quiz)
    qs = []
    for q in sorted(quiz.questions, key=lambda q: q.position):
        item = {"id": q.id, "quiz_id": q.quiz_id, "position": q.position, "type": q.type, "prompt": q.prompt,
                "options": q.options or [], "concept": q.concept, "source_label": q.source_label,
                "source_quote": q.source_quote, "source_chunk_id": q.source_chunk_id}
        if include_answers:
            item.update({"answer": q.answer or {}, "explanation": q.explanation})
        qs.append(item)
    data["questions"] = qs
    return data


def deck_out(db, deck: FlashcardDeck, user_id: str) -> dict:
    cards = []
    now = datetime.utcnow()
    due_count = 0
    mastery_sum = 0
    for c in sorted(deck.cards, key=lambda x: x.created_at or now):
        sched = c.schedule or db.scalar(select(ReviewSchedule).where(ReviewSchedule.flashcard_id == c.id))
        due = bool(sched and sched.due_at <= now)
        if due:
            due_count += 1
        mastery_sum += sched.mastery if sched else 0
        cards.append({"id": c.id, "deck_id": c.deck_id, "front": c.front, "back": c.back, "concept": c.concept or "",
                      "source_chunk_id": c.source_chunk_id, "source_label": c.source_label or "",
                      "source_quote": c.source_quote or "", "created_at": iso(c.created_at),
                      "schedule": {"due_at": iso(sched.due_at) if sched else None, "interval_days": sched.interval_days if sched else 0,
                                   "ease_factor": sched.ease_factor if sched else 2.5, "repetitions": sched.repetitions if sched else 0,
                                   "lapses": sched.lapses if sched else 0, "mastery": sched.mastery if sched else 0,
                                   "last_reviewed_at": iso(sched.last_reviewed_at) if sched else None,
                                   "last_rating": sched.last_rating if sched else None} if sched else None,
                      "due": due, "mastery": sched.mastery if sched else 0})
    total = len(cards)
    return {"id": deck.id, "user_id": deck.user_id, "course_id": deck.course_id, "document_id": deck.document_id,
            "title": deck.title, "description": deck.description or "", "created_at": iso(deck.created_at),
            "card_count": total, "due_count": due_count,
            "mastery_percent": round(100 * mastery_sum / (total * 5), 1) if total else 0, "cards": cards}


def note_out(note: PersonalNote) -> dict:
    return {"id": note.id, "title": note.title, "content": note.content or "", "tags": note.tags or [],
            "course_id": note.course_id, "lesson_id": note.lesson_id, "document_id": note.document_id,
            "created_at": iso(note.created_at), "updated_at": iso(note.updated_at)}
