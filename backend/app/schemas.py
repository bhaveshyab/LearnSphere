from typing import Any

from pydantic import BaseModel, Field


class RegisterBody(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(default="", max_length=100)


class LoginBody(BaseModel):
    email: str
    password: str


class ForgotBody(BaseModel):
    email: str


class ResetBody(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=128)


class SupabaseBody(BaseModel):
    access_token: str


class ChangePasswordBody(BaseModel):
    current_password: str | None = None
    new_password: str = Field(min_length=8, max_length=128)


class UserUpdateBody(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    avatar_url: str | None = None
    bio: str | None = Field(default=None, max_length=1000)


class OnboardingBody(BaseModel):
    interests: list[str] = Field(default_factory=list, max_length=20)
    learning_goals: list[str] = Field(default_factory=list, max_length=10)
    learning_language: str = "en"
    ui_language: str = "en"
    audio_language: str | None = None
    learning_style: str = "interactive"
    knowledge_level: str = "beginner"
    daily_goal_minutes: int = Field(default=20, ge=5, le=240)


class PreferencesBody(BaseModel):
    daily_goal_minutes: int | None = Field(default=None, ge=5, le=240)
    learning_language: str | None = None
    ui_language: str | None = None
    audio_language: str | None = None
    learning_style: str | None = None
    knowledge_level: str | None = None
    weekly_goal_days: int | None = Field(default=None, ge=1, le=7)
    auto_download: bool | None = None
    wifi_only_downloads: bool | None = None
    precache_count: int | None = Field(default=None, ge=0, le=10)
    reduced_motion: bool | None = None
    email_reminders: bool | None = None
    tts_voice: str | None = None


class GoalBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    target_value: int = Field(default=20, ge=1, le=100000)
    goal_type: str = "daily_minutes"
    target_date: str | None = None


class DocumentUpdateBody(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    folder_id: str | None = None


class PasteBody(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    text: str = Field(min_length=20, max_length=2_000_000)
    folder_id: str | None = None


class UrlBody(BaseModel):
    url: str
    title: str | None = None
    folder_id: str | None = None


class FolderBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class CourseGenerateBody(BaseModel):
    document_ids: list[str] = Field(min_length=1)
    title: str = Field(default="", max_length=280)
    objective: str = Field(default="", max_length=1000)
    difficulty: str = "beginner"
    language: str = "en"
    lesson_duration: int = Field(default=10, ge=3, le=60)
    chapter_count: int = Field(default=3, ge=1, le=8)
    lessons_per_chapter: int = Field(default=2, ge=1, le=3)
    learning_format: str = "interactive"
    explanation_depth: str = "balanced"
    mode: str = "auto"  # auto | ollama | extractive


class CourseUpdateBody(BaseModel):
    title: str | None = Field(default=None, max_length=280)
    description: str | None = None
    overview: str | None = None
    objective: str | None = None
    objectives: list[str] | None = None
    difficulty: str | None = None
    language: str | None = None
    is_public: bool | None = None
    status: str | None = None
    emoji: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    learning_format: str | None = None
    explanation_depth: str | None = None


class ChapterUpdateBody(BaseModel):
    title: str | None = None
    summary: str | None = None
    position: int | None = None


class ChapterCreateBody(BaseModel):
    title: str = Field(min_length=1, max_length=280)
    summary: str = ""


class LessonUpdateBody(BaseModel):
    title: str | None = None
    summary: str | None = None
    chapter_id: str | None = None
    position: int | None = None
    content: dict[str, Any] | None = None


class RegenerateBody(BaseModel):
    instructions: str = Field(default="", max_length=1500)
    mode: str = "auto"  # auto | ollama | extractive


class TranslateBody(BaseModel):
    language: str


class ConversationBody(BaseModel):
    course_id: str | None = None
    document_id: str | None = None
    title: str | None = None


class MessageBody(BaseModel):
    content: str = Field(min_length=1, max_length=6000)
    mode: str = "standard"


class QuickAskBody(BaseModel):
    lesson_id: str
    question: str = Field(min_length=1, max_length=2000)
    mode: str = "example"


class QuizGenerateBody(BaseModel):
    course_id: str | None = None
    lesson_id: str | None = None
    document_id: str | None = None
    title: str | None = None
    count: int = Field(default=5, ge=1, le=20)
    difficulty: str = "adaptive"
    types: list[str] | None = None
    mode: str = "auto"


class QuizCheckBody(BaseModel):
    question_id: str
    answer: Any = None


class QuizSubmitBody(BaseModel):
    answers: dict[str, Any] = Field(default_factory=dict)
    duration_seconds: int = Field(default=0, ge=0, le=86400)


class QuizRetryBody(BaseModel):
    question_ids: list[str] = Field(default_factory=list)


class DeckGenerateBody(BaseModel):
    course_id: str | None = None
    document_id: str | None = None
    lesson_id: str | None = None
    title: str | None = None
    count: int = Field(default=8, ge=1, le=30)
    mode: str = "auto"


class DeckCreateBody(BaseModel):
    title: str = Field(min_length=1, max_length=280)
    description: str = ""


class CardCreateBody(BaseModel):
    front: str = Field(min_length=1, max_length=1000)
    back: str = Field(min_length=1, max_length=4000)
    concept: str = ""
    source_label: str = ""


class CardUpdateBody(BaseModel):
    front: str | None = None
    back: str | None = None
    concept: str | None = None


class ReviewBody(BaseModel):
    rating: str


class NoteBody(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = ""
    tags: list[str] = Field(default_factory=list)
    course_id: str | None = None
    lesson_id: str | None = None
    document_id: str | None = None


class NoteUpdateBody(BaseModel):
    title: str | None = None
    content: str | None = None
    tags: list[str] | None = None


class ProgressBody(BaseModel):
    progress_percent: int | None = Field(default=None, ge=0, le=100)
    seconds_delta: int | None = Field(default=None, ge=0, le=300)
    last_position: int | None = Field(default=None, ge=0)
    completed: bool | None = None


class BookmarkBody(BaseModel):
    sentence_index: int = Field(ge=0)
    label: str = ""
    note: str = ""


class ActionCompleteBody(BaseModel):
    reflection: str = Field(default="", max_length=4000)


class GroupCreateBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    subject: str = "General"
    is_private: bool = True


class GroupJoinBody(BaseModel):
    invite_code: str = Field(min_length=4, max_length=16)


class ShareCourseBody(BaseModel):
    course_id: str


class GroupNoteBody(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = ""


class ChallengeBody(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    description: str = ""
    target_type: str = "minutes"  # minutes | lessons | cards | quizzes
    target_count: int = Field(default=60, ge=1, le=10000)
    due_date: str | None = None


class NotionExportBody(BaseModel):
    course_id: str
    token: str = Field(min_length=10)
    parent_page_id: str = Field(min_length=10)
    remember: bool = True


class TTSBody(BaseModel):
    language: str | None = None
    voice: str | None = None


# ---------------------------------------------------------------------------
# Book library and reading
# ---------------------------------------------------------------------------

class BookShelfBody(BaseModel):
    status: str | None = None  # want_to_read | reading | finished | abandoned
    is_favourite: bool | None = None


class BookProgressBody(BaseModel):
    chapter_id: str | None = None
    chapter_position: int | None = Field(default=None, ge=0)
    page: int | None = Field(default=None, ge=1)
    scroll_percent: float | None = Field(default=None, ge=0, le=100)
    progress_percent: float | None = Field(default=None, ge=0, le=100)
    seconds_delta: int | None = Field(default=None, ge=0, le=3600)
    pages_delta: float | None = Field(default=None, ge=0, le=200)


class BookBookmarkBody(BaseModel):
    chapter_id: str | None = None
    chapter_position: int = 0
    page_number: int | None = None
    position: str = ""
    label: str = Field(default="", max_length=300)
    note: str = ""


class BookHighlightBody(BaseModel):
    chapter_id: str | None = None
    page_number: int | None = None
    chapter_position: int = 0
    quote: str = Field(min_length=1, max_length=6000)
    note: str = ""
    color: str = "gold"


class BookHighlightUpdateBody(BaseModel):
    note: str | None = None
    color: str | None = None


class BookNoteBody(BaseModel):
    chapter_id: str | None = None
    page_number: int | None = None
    chapter_position: int = 0
    quote: str = ""
    content: str = Field(min_length=1, max_length=20000)


class BookNoteUpdateBody(BaseModel):
    content: str | None = Field(default=None, max_length=20000)
    quote: str | None = None


class BookReviewBody(BaseModel):
    rating: int = Field(ge=1, le=5)
    title: str = Field(default="", max_length=200)
    body: str = Field(default="", max_length=8000)
    contains_spoilers: bool = False


class CollectionBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)


class CollectionBookBody(BaseModel):
    book_id: str


class ReaderProfileBody(BaseModel):
    monthly_goal_minutes: int | None = Field(default=None, ge=30, le=20000)
    monthly_goal_books: int | None = Field(default=None, ge=1, le=100)
    hide_adult: bool | None = None


class AgeVerifyBody(BaseModel):
    confirm: bool = False


class BookAskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    chapter_id: str | None = None
    mode: str = "ask"  # ask | explain | discussion


class BookSummarizeBody(BaseModel):
    chapter_id: str | None = None


class BookExplainBody(BaseModel):
    passage: str = Field(min_length=10, max_length=6000)
    chapter_id: str | None = None
    page_number: int | None = None


class BookDiscussionBody(BaseModel):
    chapter_id: str | None = None
    count: int = Field(default=6, ge=2, le=12)
    mode: str = "auto"


class BookStudyBody(BaseModel):
    chapter_id: str | None = None
    passage: str | None = Field(default=None, max_length=8000)
    count: int = Field(default=6, ge=1, le=20)
    mode: str = "auto"  # auto | ollama | extractive


class BookRecommendBody(BaseModel):
    preference: str = Field(default="", max_length=1500)
    include_adult: bool = False


class OpenLibraryImportBody(BaseModel):
    work_key: str = Field(min_length=3, max_length=80)
    category: str = Field(min_length=2, max_length=80)


class AdminMetadataBookBody(BaseModel):
    title: str = Field(min_length=1, max_length=320)
    author: str = Field(min_length=1, max_length=220)
    description: str = ""
    category: str
    publication_year: int | None = Field(default=None, ge=1, le=2100)
    page_count: int = Field(default=0, ge=0)
    language: str = "en"
    cover_url: str | None = None
    source_url: str | None = None
    borrow_url: str | None = None
    purchase_url: str | None = None
    rights: str = "external"
    is_adult: bool | None = None
    tags: list[str] = Field(default_factory=list)
    content_warnings: list[str] = Field(default_factory=list)
    is_staff_pick: bool = False
    is_bestseller: bool = False
    is_hidden_gem: bool = False
    is_published: bool = True


class AdminBookUpdateBody(BaseModel):
    title: str | None = None
    author: str | None = None
    description: str | None = None
    category: str | None = None
    publication_year: int | None = None
    page_count: int | None = None
    language: str | None = None
    cover_url: str | None = None
    source_url: str | None = None
    borrow_url: str | None = None
    purchase_url: str | None = None
    is_adult: bool | None = None
    tags: list[str] | None = None
    content_warnings: list[str] | None = None
    is_staff_pick: bool | None = None
    is_bestseller: bool | None = None
    is_hidden_gem: bool | None = None
    is_published: bool | None = None
