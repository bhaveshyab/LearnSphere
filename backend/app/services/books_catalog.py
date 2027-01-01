"""Book categories and small catalog helpers."""
from __future__ import annotations

CATEGORIES: list[dict] = [
    {"slug": "self-help-and-personal-development", "name": "Self-help and Personal Development", "emoji": "🌱", "accent": "#78916C", "adult": False,
     "description": "Habits, focus, confidence and practical tools to grow a little every day."},
    {"slug": "psychology-and-mental-health", "name": "Psychology and Mental Health", "emoji": "🧠", "accent": "#7C8FA6", "adult": False,
     "description": "How the mind works, how people behave, and how to care for mental health."},
    {"slug": "biography-and-autobiography", "name": "Biography and Autobiography", "emoji": "🎖️", "accent": "#B98250", "adult": False,
     "description": "Real lives told in full: leaders, artists, scientists and ordinary people."},
    {"slug": "memoirs", "name": "Memoirs", "emoji": "🪶", "accent": "#A58F7A", "adult": False,
     "description": "Personal stories, reflections and memories from a single life."},
    {"slug": "romance", "name": "Romance", "emoji": "💌", "accent": "#C97C7C", "adult": False,
     "description": "Love stories, from enduring classics to modern favourites."},
    {"slug": "contemporary-romance", "name": "Contemporary Romance", "emoji": "💞", "accent": "#D98C8C", "adult": False,
     "description": "Modern love, witty banter and feel-good romance."},
    {"slug": "dark-romance", "name": "Dark Romance", "emoji": "🖤", "accent": "#5C4A44", "adult": True,
     "description": "Intense, mature romance with dark themes. 18+ only."},
    {"slug": "smut-and-erotica-18", "name": "Smut and Erotica (18+)", "emoji": "🔞", "accent": "#9C4F41", "adult": True,
     "description": "Adult erotica and sexually explicit literature. 18+ only."},
    {"slug": "fantasy-and-fiction", "name": "Fantasy and Fiction", "emoji": "🐉", "accent": "#78916C", "adult": False,
     "description": "Magic, wonder, imaginary worlds and unforgettable stories."},
    {"slug": "mystery-and-thriller", "name": "Mystery and Thriller", "emoji": "🔍", "accent": "#6F4E37", "adult": False,
     "description": "Clues, crimes, twists and page-turning suspense."},
    {"slug": "science-fiction", "name": "Science Fiction", "emoji": "🚀", "accent": "#7C8FA6", "adult": False,
     "description": "Time travel, distant planets and futures shaped by science."},
    {"slug": "philosophy", "name": "Philosophy", "emoji": "🏛️", "accent": "#A58F7A", "adult": False,
     "description": "Big questions about life, knowledge, ethics and how to live well."},
    {"slug": "history", "name": "History", "emoji": "📜", "accent": "#B98250", "adult": False,
     "description": "Past civilisations, turning points and the people who shaped them."},
    {"slug": "business-and-finance", "name": "Business and Finance", "emoji": "💼", "accent": "#D49B53", "adult": False,
     "description": "Money, startups, management and smart financial habits."},
    {"slug": "science-and-technology", "name": "Science and Technology", "emoji": "🔬", "accent": "#78916C", "adult": False,
     "description": "Physics, biology, computing and the ideas behind modern technology."},
    {"slug": "poetry", "name": "Poetry", "emoji": "✒️", "accent": "#B96858", "adult": False,
     "description": "Verse collections, sonnets and poems to read slowly."},
    {"slug": "classics", "name": "Classics", "emoji": "📚", "accent": "#6F4E37", "adult": False,
     "description": "Timeless literature that still shapes how we read today."},
    {"slug": "young-adult", "name": "Young Adult", "emoji": "🎒", "accent": "#D49B53", "adult": False,
     "description": "Coming-of-age stories, adventures and romance for teen and YA readers."},
    {"slug": "academic-and-educational", "name": "Academic and Educational Books", "emoji": "🎓", "accent": "#78916C", "adult": False,
     "description": "Study skills, teaching, reference works and serious scholarship."},
]

BY_SLUG = {c["slug"]: c for c in CATEGORIES}
ADULT_SLUGS = {c["slug"] for c in CATEGORIES if c["adult"]}

SELF_HELP_SLUG = "self-help-and-personal-development"

# 16 Self-help subcategories. `keywords` match real book titles, subjects and tags.
# `ol_query` is the Open Library subject query used to fetch real metadata.
SELF_HELP_SUBCATEGORIES: list[dict] = [
    {"slug": "personal-development", "name": "Personal Development", "emoji": "🌱",
     "description": "Grow skills, mindset and direction in everyday life.",
     "keywords": ["personal development", "self-actualization", "self realization", "personal growth", "success"],
     "ol_query": 'subject:"personal development"'},
    {"slug": "self-improvement", "name": "Self Improvement", "emoji": "📈",
     "description": "Practical advice for becoming a better version of yourself.",
     "keywords": ["self-improvement", "self improvement", "self-help", "self help", "conduct of life", "character"],
     "ol_query": 'subject:"self-help"'},
    {"slug": "productivity-and-time-management", "name": "Productivity and Time Management", "emoji": "⏱️",
     "description": "Use time well, focus deeply and get important work done.",
     "keywords": ["time management", "productivity", "time management", "getting things done", "efficiency", "industriousness"],
     "ol_query": 'subject:"time management"'},
    {"slug": "habits-and-behaviour", "name": "Habits and Behaviour", "emoji": "🔁",
     "description": "How habits form, why behaviour sticks and how to change it.",
     "keywords": ["habits", "habit", "behavior", "behaviour", "behavior modification", "conduct of life"],
     "ol_query": 'subject:"habits"'},
    {"slug": "emotional-intelligence", "name": "Emotional Intelligence", "emoji": "💛",
     "description": "Understand feelings, manage emotions and read other people.",
     "keywords": ["emotional intelligence", "emotions", "emotional", "anger", "empathy", "feelings"],
     "ol_query": 'subject:"emotional intelligence"'},
    {"slug": "confidence-and-self-esteem", "name": "Confidence and Self-esteem", "emoji": "💪",
     "description": "Build self-respect, courage and trust in your own ability.",
     "keywords": ["self-esteem", "self esteem", "confidence", "self-confidence", "self-reliance", "assertiveness"],
     "ol_query": 'subject:"self-esteem"'},
    {"slug": "communication-skills", "name": "Communication Skills", "emoji": "🗣️",
     "description": "Speak clearly, listen well and write with purpose.",
     "keywords": ["communication", "public speaking", "speaking", "writing", "conversation", "persuasion", "rhetoric"],
     "ol_query": 'subject:"communication"'},
    {"slug": "leadership", "name": "Leadership", "emoji": "🧭",
     "description": "Lead teams, make decisions and serve people well.",
     "keywords": ["leadership", "management", "leaders", "executive ability", "administration"],
     "ol_query": 'subject:"leadership"'},
    {"slug": "mindfulness-and-meditation", "name": "Mindfulness and Meditation", "emoji": "🧘",
     "description": "Calm the mind, pay attention and practise meditation.",
     "keywords": ["mindfulness", "meditation", "yoga", "contemplation", "breathing", "present moment"],
     "ol_query": 'subject:"mindfulness"'},
    {"slug": "mental-wellbeing", "name": "Mental Wellbeing", "emoji": "🌤️",
     "description": "Care for mental health, lower stress and build resilience.",
     "keywords": ["mental health", "well-being", "wellbeing", "stress", "anxiety", "depression", "resilience", "worry"],
     "ol_query": 'subject:"mental health"'},
    {"slug": "motivation-and-discipline", "name": "Motivation and Discipline", "emoji": "🔥",
     "description": "Find drive, keep promises to yourself and stay consistent.",
     "keywords": ["motivation", "discipline", "will", "willpower", "determination", "perseverance", "concentration"],
     "ol_query": 'subject:"motivation"'},
    {"slug": "relationships", "name": "Relationships", "emoji": "🤝",
     "description": "Build healthy bonds with partners, family, friends and colleagues.",
     "keywords": ["relationships", "marriage", "love", "friendship", "interpersonal relations", "family", "parenting"],
     "ol_query": 'subject:"interpersonal relations"'},
    {"slug": "financial-literacy", "name": "Financial Literacy", "emoji": "💰",
     "description": "Understand money, save, invest and plan for the future.",
     "keywords": ["finance, personal", "personal finance", "money", "wealth", "investing", "budget", "saving", "financial"],
     "ol_query": 'subject:"finance, personal"'},
    {"slug": "career-development", "name": "Career Development", "emoji": "🎯",
     "description": "Choose work, grow skills and build a career you value.",
     "keywords": ["career", "vocational guidance", "career development", "job", "profession", "vocation", "success in business"],
     "ol_query": 'subject:"career development"'},
    {"slug": "decision-making", "name": "Decision Making", "emoji": "⚖️",
     "description": "Make better choices with clear thinking and good judgement.",
     "keywords": ["decision making", "decision-making", "judgment", "choice", "problem solving", "strategy"],
     "ol_query": 'subject:"decision making"'},
    {"slug": "critical-thinking", "name": "Critical Thinking", "emoji": "🧩",
     "description": "Question claims, weigh evidence and reason without bias.",
     "keywords": ["critical thinking", "logic", "reasoning", "thought and thinking", "fallacies", "skepticism", "debate", "argument"],
     "ol_query": 'subject:"critical thinking"'},
]

SUB_BY_SLUG = {s["slug"]: s for s in SELF_HELP_SUBCATEGORIES}


def subcategory_name(slug: str | None) -> str | None:
    if not slug:
        return None
    return (SUB_BY_SLUG.get(slug) or {}).get("name")


def guess_subcategory(title: str, subjects: list[str] | None = None) -> str | None:
    """Pick the best Self-help subcategory from a title and real subject tags."""
    text = " ".join([title or ""] + [str(s) for s in (subjects or [])]).lower()
    if not text.strip():
        return None
    best, best_hits = None, 0
    for sub in SELF_HELP_SUBCATEGORIES:
        hits = sum(1 for kw in sub["keywords"] if kw in text)
        if hits > best_hits:
            best, best_hits = sub["slug"], hits
    return best

_WARNING_HINTS = [
    ("explicit", "Explicit sexual content"),
    ("erotica", "Sexually explicit content"),
    ("18+", "Adults only (18+)"),
    ("violence", "Violence"),
    ("stalking", "Stalking"),
    ("bullying", "Bullying"),
    ("BDSM", "BDSM themes"),
    ("domestic violence", "Domestic violence"),
    ("war", "War and conflict"),
    ("trauma", "Trauma and recovery"),
    ("mature themes", "Mature themes"),
    ("dark romance", "Dark themes"),
]


def category_name(slug: str) -> str:
    return BY_SLUG.get(slug or "", {"name": slug or "General"}).get("name", slug or "General")


def is_adult_category(slug: str | None) -> bool:
    return (slug or "") in ADULT_SLUGS


def warnings_from_tags(tags: list[str] | None, adult: bool) -> list[str]:
    tags = tags or []
    out: list[str] = []
    lowered = [t.lower() for t in tags]
    for key, label in _WARNING_HINTS:
        if key.lower() in lowered and label not in out:
            out.append(label)
    if adult and not out:
        out.append("Mature themes")
    return out[:6]


def slugify(text: str) -> str:
    import re
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:120] or "book"
