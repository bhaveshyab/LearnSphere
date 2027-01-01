import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from .database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")
EmbeddingType = JSON().with_variant(Vector(384), "postgresql")


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    id = Column(String(36), primary_key=True, default=new_id)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=True)
    name = Column(String(120), nullable=False, default="Learner")
    avatar_url = Column(Text, nullable=True)
    auth_provider = Column(String(30), nullable=False, default="local")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Profile(Base):
    __tablename__ = "profiles"
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    bio = Column(Text, default="")
    onboarding_completed = Column(Boolean, default=False, nullable=False)
    interests = Column(JSONType, default=list)
    learning_goals = Column(JSONType, default=list)
    learning_style = Column(String(30), default="interactive")
    knowledge_level = Column(String(30), default="beginner")
    daily_goal_minutes = Column(Integer, default=20)
    learning_language = Column(String(10), default="en")
    ui_language = Column(String(10), default="en")
    audio_language = Column(String(10), default="en")
    streak_count = Column(Integer, default=0)
    longest_streak = Column(Integer, default=0)
    last_active_date = Column(String(10), nullable=True)
    weekly_goal_days = Column(Integer, default=5)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class UserPreference(Base):
    __tablename__ = "user_preferences"
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    auto_download = Column(Boolean, default=False)
    wifi_only_downloads = Column(Boolean, default=True)
    precache_count = Column(Integer, default=3)
    reduced_motion = Column(Boolean, default=False)
    email_reminders = Column(Boolean, default=False)
    tts_voice = Column(String(80), default="")
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class LearningGoal(Base):
    __tablename__ = "learning_goals"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(240), nullable=False)
    goal_type = Column(String(40), default="daily_minutes")
    target_value = Column(Integer, default=20)
    target_date = Column(String(20), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow)


class Folder(Base):
    __tablename__ = "folders"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    created_at = Column(DateTime, default=utcnow)


class Document(Base):
    __tablename__ = "documents"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    folder_id = Column(String(36), ForeignKey("folders.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(300), nullable=False)
    original_name = Column(String(300), nullable=True)
    file_type = Column(String(30), nullable=False)
    source_url = Column(Text, nullable=True)
    storage_path = Column(Text, nullable=True)
    size_bytes = Column(Integer, default=0)
    status = Column(String(20), default="uploaded", nullable=False)  # uploaded | processing | ready | failed
    progress = Column(Integer, default=0)
    error = Column(Text, nullable=True)
    char_count = Column(Integer, default=0)
    page_count = Column(Integer, default=0)
    chunk_count = Column(Integer, default=0)
    language = Column(String(10), default="auto")
    extracted_text = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")
    sources = relationship("DocumentSource", back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    id = Column(String(36), primary_key=True, default=new_id)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False, default=0)
    content = Column(Text, nullable=False)
    locator = Column(JSONType, default=dict)
    label = Column(String(300), default="")
    page_number = Column(Integer, nullable=True)
    section = Column(String(300), nullable=True)
    token_count = Column(Integer, default=0)
    embedding = Column(EmbeddingType, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    document = relationship("Document", back_populates="chunks")

    __table_args__ = (Index("ix_chunks_doc_order", "document_id", "chunk_index"),)


class DocumentSource(Base):
    __tablename__ = "document_sources"
    id = Column(String(36), primary_key=True, default=new_id)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    source_type = Column(String(30), nullable=False)
    source_url = Column(Text, nullable=True)
    locator = Column(JSONType, default=dict)
    label = Column(String(300), default="")
    created_at = Column(DateTime, default=utcnow)
    document = relationship("Document", back_populates="sources")


class Course(Base):
    __tablename__ = "courses"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True)
    document_ids = Column(JSONType, default=list)
    origin_course_id = Column(String(36), nullable=True, index=True)
    title = Column(String(300), nullable=False)
    description = Column(Text, default="")
    overview = Column(Text, default="")
    objective = Column(Text, default="")
    difficulty = Column(String(30), default="beginner")
    language = Column(String(10), default="en")
    lesson_duration = Column(Integer, default=10)
    chapter_count = Column(Integer, default=3)
    learning_format = Column(String(30), default="interactive")
    explanation_depth = Column(String(30), default="balanced")
    status = Column(String(20), default="generating", nullable=False, index=True)  # generating | draft | published | failed
    progress = Column(Integer, default=0)
    generation_error = Column(Text, nullable=True)
    mode = Column(String(20), default="extractive", nullable=False)  # ai | extractive | hybrid | curated
    generation_note = Column(Text, nullable=True)
    is_public = Column(Boolean, default=False, nullable=False)
    is_curated = Column(Boolean, default=False, nullable=False, index=True)
    cover_color = Column(String(20), default="#B98250")
    emoji = Column(String(10), default="📚")
    category = Column(String(80), default="General")
    tags = Column(JSONType, default=list)
    objectives = Column(JSONType, default=list)
    estimated_minutes = Column(Integer, default=30)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    chapters = relationship("Chapter", back_populates="course", cascade="all, delete-orphan", order_by="Chapter.position")
    lessons = relationship("Lesson", back_populates="course", cascade="all, delete-orphan", order_by="Lesson.position")


class Chapter(Base):
    __tablename__ = "chapters"
    id = Column(String(36), primary_key=True, default=new_id)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(300), nullable=False)
    summary = Column(Text, default="")
    position = Column(Integer, default=0)
    course = relationship("Course", back_populates="chapters")


class Lesson(Base):
    __tablename__ = "lessons"
    id = Column(String(36), primary_key=True, default=new_id)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(String(36), ForeignKey("chapters.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(300), nullable=False)
    position = Column(Integer, default=0)
    summary = Column(Text, default="")
    content = Column(JSONType, default=dict)
    estimated_minutes = Column(Integer, default=10)
    status = Column(String(20), default="ready")
    mode = Column(String(20), default="extractive")
    language = Column(String(10), default="en")
    generation_note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    course = relationship("Course", back_populates="lessons")


class LessonSource(Base):
    __tablename__ = "lesson_sources"
    id = Column(String(36), primary_key=True, default=new_id)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_id = Column(String(36), ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    label = Column(String(300), default="")
    quote = Column(Text, default="")
    locator = Column(JSONType, default=dict)
    created_at = Column(DateTime, default=utcnow)


class GeneratedSummary(Base):
    __tablename__ = "generated_summaries"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=True)
    kind = Column(String(30), default="lesson")
    content = Column(Text, nullable=False)
    language = Column(String(10), default="en")
    created_at = Column(DateTime, default=utcnow)


class Quiz(Base):
    __tablename__ = "quizzes"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=True, index=True)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=True, index=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(300), nullable=False)
    difficulty = Column(String(30), default="adaptive")
    mode = Column(String(20), default="extractive")
    created_at = Column(DateTime, default=utcnow)
    questions = relationship("QuizQuestion", back_populates="quiz", cascade="all, delete-orphan", order_by="QuizQuestion.position")


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"
    id = Column(String(36), primary_key=True, default=new_id)
    quiz_id = Column(String(36), ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, default=0)
    type = Column(String(30), nullable=False)
    prompt = Column(Text, nullable=False)
    options = Column(JSONType, default=list)
    answer = Column(JSONType, default=dict)
    explanation = Column(Text, default="")
    concept = Column(String(160), default="")
    source_chunk_id = Column(String(36), nullable=True)
    source_label = Column(String(300), default="")
    source_quote = Column(Text, default="")
    quiz = relationship("Quiz", back_populates="questions")


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"
    id = Column(String(36), primary_key=True, default=new_id)
    quiz_id = Column(String(36), ForeignKey("quizzes.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    answers = Column(JSONType, default=dict)
    score = Column(Float, default=0)
    max_score = Column(Float, default=0)
    correct_count = Column(Integer, default=0)
    total = Column(Integer, default=0)
    weak_concepts = Column(JSONType, default=list)
    duration_seconds = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class FlashcardDeck(Base):
    __tablename__ = "flashcard_decks"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True)
    origin_deck_id = Column(String(36), nullable=True)
    title = Column(String(300), nullable=False)
    description = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)
    cards = relationship("Flashcard", back_populates="deck", cascade="all, delete-orphan")


class Flashcard(Base):
    __tablename__ = "flashcards"
    id = Column(String(36), primary_key=True, default=new_id)
    deck_id = Column(String(36), ForeignKey("flashcard_decks.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    front = Column(Text, nullable=False)
    back = Column(Text, nullable=False)
    concept = Column(String(160), default="")
    source_chunk_id = Column(String(36), nullable=True)
    source_label = Column(String(300), default="")
    source_quote = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)
    deck = relationship("FlashcardDeck", back_populates="cards")
    schedule = relationship("ReviewSchedule", back_populates="card", uselist=False, cascade="all, delete-orphan")


class ReviewSchedule(Base):
    __tablename__ = "review_schedules"
    id = Column(String(36), primary_key=True, default=new_id)
    flashcard_id = Column(String(36), ForeignKey("flashcards.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    ease_factor = Column(Float, default=2.5, nullable=False)
    interval_days = Column(Float, default=0, nullable=False)
    repetitions = Column(Integer, default=0, nullable=False)
    lapses = Column(Integer, default=0, nullable=False)
    due_at = Column(DateTime, default=utcnow, nullable=False, index=True)
    last_reviewed_at = Column(DateTime, nullable=True)
    last_rating = Column(String(10), nullable=True)
    mastery = Column(Integer, default=0, nullable=False)
    card = relationship("Flashcard", back_populates="schedule")


class LearningProgress(Base):
    __tablename__ = "learning_progress"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), default="in_progress")
    progress_percent = Column(Integer, default=0)
    seconds_spent = Column(Integer, default=0)
    last_position = Column(Integer, default=0)
    completed_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "lesson_id", name="uq_progress_user_lesson"),)


class Bookmark(Base):
    __tablename__ = "bookmarks"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    sentence_index = Column(Integer, default=0)
    label = Column(String(300), default="")
    note = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)


class PersonalNote(Base):
    __tablename__ = "personal_notes"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=True, index=True)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=True, index=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True, index=True)
    title = Column(String(300), default="Note")
    content = Column(Text, default="")
    tags = Column(JSONType, default=list)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class AudioAsset(Base):
    __tablename__ = "audio_assets"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    language = Column(String(10), default="en")
    provider = Column(String(20), default="edge")
    voice = Column(String(80), default="en-US-AvaNeural")
    file_path = Column(Text, nullable=True)
    duration_seconds = Column(Float, default=0)
    status = Column(String(20), default="ready")
    text_hash = Column(String(64), default="")
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)


class Download(Base):
    __tablename__ = "downloads"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), default="downloaded")
    size_bytes = Column(Integer, default=0)
    items = Column(JSONType, default=list)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class StudyGroup(Base):
    __tablename__ = "study_groups"
    id = Column(String(36), primary_key=True, default=new_id)
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    description = Column(Text, default="")
    subject = Column(String(80), default="General")
    invite_code = Column(String(16), unique=True, nullable=False, index=True)
    is_private = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class GroupMember(Base):
    __tablename__ = "group_members"
    id = Column(String(36), primary_key=True, default=new_id)
    group_id = Column(String(36), ForeignKey("study_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(20), default="member")
    joined_at = Column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_group_member"),)


class SharedCourse(Base):
    __tablename__ = "shared_courses"
    id = Column(String(36), primary_key=True, default=new_id)
    group_id = Column(String(36), ForeignKey("study_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    shared_by = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime, default=utcnow)


class GroupNote(Base):
    __tablename__ = "group_notes"
    id = Column(String(36), primary_key=True, default=new_id)
    group_id = Column(String(36), ForeignKey("study_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(300), default="Shared note")
    content = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class StudyChallenge(Base):
    __tablename__ = "study_challenges"
    id = Column(String(36), primary_key=True, default=new_id)
    group_id = Column(String(36), ForeignKey("study_groups.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(240), nullable=False)
    description = Column(Text, default="")
    target_type = Column(String(30), default="minutes")
    target_count = Column(Integer, default=60)
    due_date = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=utcnow)


class ChallengeProgress(Base):
    __tablename__ = "challenge_progress"
    id = Column(String(36), primary_key=True, default=new_id)
    challenge_id = Column(String(36), ForeignKey("study_challenges.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    progress = Column(Integer, default=0)
    completed = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    __table_args__ = (UniqueConstraint("challenge_id", "user_id", name="uq_challenge_progress"),)


class PracticalAction(Base):
    __tablename__ = "practical_actions"
    id = Column(String(36), primary_key=True, default=new_id)
    lesson_id = Column(String(36), ForeignKey("lessons.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(300), nullable=False)
    description = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow)


class ActionCompletion(Base):
    __tablename__ = "action_completions"
    id = Column(String(36), primary_key=True, default=new_id)
    action_id = Column(String(36), ForeignKey("practical_actions.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    reflection = Column(Text, default="")
    completed_at = Column(DateTime, default=utcnow, nullable=False)


class TutorConversation(Base):
    __tablename__ = "tutor_conversations"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(String(36), ForeignKey("courses.id", ondelete="CASCADE"), nullable=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=True)
    title = Column(String(240), default="New conversation")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    messages = relationship("TutorMessage", back_populates="conversation", cascade="all, delete-orphan", order_by="TutorMessage.created_at")


class TutorMessage(Base):
    __tablename__ = "tutor_messages"
    id = Column(String(36), primary_key=True, default=new_id)
    conversation_id = Column(String(36), ForeignKey("tutor_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    citations = Column(JSONType, default=list)
    mode = Column(String(30), default="standard")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    conversation = relationship("TutorConversation", back_populates="messages")


class Integration(Base):
    __tablename__ = "integrations"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(40), nullable=False)
    status = Column(String(20), default="configured")
    account_name = Column(String(160), default="")
    config = Column(JSONType, default=dict)
    encrypted_credentials = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    __table_args__ = (UniqueConstraint("user_id", "provider", name="uq_integration_user_provider"),)


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utcnow)


class ActivityLog(Base):
    __tablename__ = "activity_log"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    activity_type = Column(String(30), nullable=False)  # lesson | quiz | review | action
    ref_id = Column(String(36), nullable=True)
    minutes = Column(Float, default=0)
    occurred_on = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    created_at = Column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (Index("ix_activity_user_date", "user_id", "occurred_on"),)


# ---------------------------------------------------------------------------
# Digital book library and reading experience
# ---------------------------------------------------------------------------

class Book(Base):
    __tablename__ = "books"
    id = Column(String(36), primary_key=True, default=new_id)
    slug = Column(String(160), unique=True, nullable=False, index=True)
    source = Column(String(30), nullable=False, default="learnsphere")  # gutenberg | openlibrary | archive | admin | learnsphere
    source_id = Column(String(80), nullable=True, index=True)
    title = Column(String(320), nullable=False)
    author = Column(String(220), nullable=False, default="Unknown author")
    description = Column(Text, default="")
    category = Column(String(80), nullable=False, index=True)
    subcategory = Column(String(80), nullable=True, index=True)  # Self-help subcategory slug
    publication_year = Column(Integer, nullable=True)
    page_count = Column(Integer, default=0)
    language = Column(String(10), default="en")
    cover_url = Column(Text, nullable=True)
    source_url = Column(Text, nullable=True)
    download_url = Column(Text, nullable=True)
    format = Column(String(10), default="none")  # epub | pdf | txt | none
    rights = Column(String(30), default="external")  # public_domain | licensed | external
    rights_basis = Column(Text, nullable=True)
    can_host_full_text = Column(Boolean, default=False, nullable=False)
    content_status = Column(String(20), default="none", nullable=False)  # none | remote | ready
    file_path = Column(Text, nullable=True)
    is_adult = Column(Boolean, default=False, nullable=False, index=True)
    tags = Column(JSONType, default=list)
    content_warnings = Column(JSONType, default=list)
    external_rating = Column(Float, nullable=True)
    external_rating_count = Column(Integer, default=0)
    rating_avg = Column(Float, default=0.0, nullable=False)
    rating_count = Column(Integer, default=0, nullable=False)
    view_count = Column(Integer, default=0, nullable=False)
    read_count = Column(Integer, default=0, nullable=False)
    added_count = Column(Integer, default=0, nullable=False)
    is_staff_pick = Column(Boolean, default=False, nullable=False)
    is_bestseller = Column(Boolean, default=False, nullable=False)
    is_hidden_gem = Column(Boolean, default=False, nullable=False)
    is_published = Column(Boolean, default=True, nullable=False, index=True)
    open_library_key = Column(String(80), nullable=True)
    borrow_url = Column(Text, nullable=True)
    purchase_url = Column(Text, nullable=True)
    toc = Column(JSONType, default=list)
    chapter_count = Column(Integer, default=0)
    chunk_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    chapters = relationship("BookChapter", back_populates="book", cascade="all, delete-orphan", order_by="BookChapter.position")
    chunks = relationship("BookChunk", back_populates="book", cascade="all, delete-orphan")


class BookChapter(Base):
    __tablename__ = "book_chapters"
    id = Column(String(36), primary_key=True, default=new_id)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, default=0, nullable=False)
    kind = Column(String(20), default="chapter")  # chapter | page
    title = Column(String(400), nullable=False, default="")
    html = Column(Text, nullable=True)
    text = Column(Text, nullable=False, default="")
    page_number = Column(Integer, nullable=True)
    char_count = Column(Integer, default=0)
    book = relationship("Book", back_populates="chapters")
    __table_args__ = (Index("ix_book_chapters_order", "book_id", "position"),)


class BookChunk(Base):
    __tablename__ = "book_chunks"
    id = Column(String(36), primary_key=True, default=new_id)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(String(36), ForeignKey("book_chapters.id", ondelete="CASCADE"), nullable=True, index=True)
    position = Column(Integer, default=0, nullable=False)
    content = Column(Text, nullable=False)
    label = Column(String(400), default="")
    chapter_title = Column(String(400), default="")
    page_number = Column(Integer, nullable=True)
    embedding = Column(EmbeddingType, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    book = relationship("Book", back_populates="chunks")
    __table_args__ = (Index("ix_book_chunks_order", "book_id", "position"),)


class BookshelfItem(Base):
    __tablename__ = "bookshelf_items"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), default="want_to_read", nullable=False)  # want_to_read | reading | finished | abandoned
    is_favourite = Column(Boolean, default=False, nullable=False)
    added_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "book_id", name="uq_bookshelf_user_book"),)


class ReadingCollection(Base):
    __tablename__ = "reading_collections"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    items = relationship("CollectionBook", back_populates="collection", cascade="all, delete-orphan")


class CollectionBook(Base):
    __tablename__ = "collection_books"
    id = Column(String(36), primary_key=True, default=new_id)
    collection_id = Column(String(36), ForeignKey("reading_collections.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    added_at = Column(DateTime, default=utcnow, nullable=False)
    collection = relationship("ReadingCollection", back_populates="items")
    __table_args__ = (UniqueConstraint("collection_id", "book_id", name="uq_collection_book"),)


class ReadingProgress(Base):
    __tablename__ = "reading_progress"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    current_chapter_id = Column(String(36), nullable=True)
    current_chapter_position = Column(Integer, default=0, nullable=False)
    current_page = Column(Integer, default=1, nullable=False)
    scroll_percent = Column(Float, default=0.0, nullable=False)
    progress_percent = Column(Float, default=0.0, nullable=False)
    seconds_read = Column(Integer, default=0, nullable=False)
    pages_read = Column(Float, default=0.0, nullable=False)
    started_at = Column(DateTime, default=utcnow, nullable=False)
    last_read_at = Column(DateTime, default=utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint("user_id", "book_id", name="uq_reading_progress_user_book"),)



class ReadingActivity(Base):
    __tablename__ = "reading_activity"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=True, index=True)
    day = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    seconds = Column(Integer, default=0, nullable=False)
    pages = Column(Float, default=0.0, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (Index("ix_reading_activity_user_day", "user_id", "day"),)


class BookBookmark(Base):
    __tablename__ = "book_bookmarks"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(String(36), nullable=True)
    chapter_position = Column(Integer, default=0, nullable=False)
    page_number = Column(Integer, nullable=True)
    position = Column(Text, default="")
    label = Column(String(300), default="")
    note = Column(Text, default="")
    created_at = Column(DateTime, default=utcnow, nullable=False)


class BookHighlight(Base):
    __tablename__ = "book_highlights"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(String(36), nullable=True)
    page_number = Column(Integer, nullable=True)
    chapter_position = Column(Integer, default=0, nullable=False)
    quote = Column(Text, nullable=False)
    note = Column(Text, default="")
    color = Column(String(20), default="gold")
    created_at = Column(DateTime, default=utcnow, nullable=False)


class BookNote(Base):
    __tablename__ = "book_notes"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    chapter_id = Column(String(36), nullable=True)
    page_number = Column(Integer, nullable=True)
    chapter_position = Column(Integer, default=0, nullable=False)
    quote = Column(Text, default="")
    content = Column(Text, nullable=False, default="")
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class BookReview(Base):
    __tablename__ = "book_reviews"
    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    book_id = Column(String(36), ForeignKey("books.id", ondelete="CASCADE"), nullable=False, index=True)
    rating = Column(Integer, nullable=False, default=5)
    title = Column(String(200), default="")
    body = Column(Text, default="")
    contains_spoilers = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "book_id", name="uq_book_review_user_book"),)


class ReaderProfile(Base):
    __tablename__ = "reader_profiles"
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    adult_verified_at = Column(DateTime, nullable=True)
    hide_adult = Column(Boolean, default=True, nullable=False)
    monthly_goal_minutes = Column(Integer, default=600, nullable=False)
    monthly_goal_books = Column(Integer, default=2, nullable=False)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class BookAdmin(Base):
    __tablename__ = "book_admins"
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)
