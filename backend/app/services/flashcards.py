"""Flashcard generation and SM-2 spaced repetition."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from ..models import Flashcard, FlashcardDeck, ReviewSchedule
from .ai import AIOutputError, AIUnavailable, ai_status, require_json
from .courses import _chunks_for_plan, _normalize_flashcard
from .question_bank import make_flashcards


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def build_cards(chunks, *, count: int = 8, prefer: str = "auto") -> tuple[list[dict], str, str]:
    count = max(1, min(30, int(count or 8)))
    if prefer != "extractive":
        status = await ai_status()
        if status["reachable"] and status["model_available"]:
            refs = list(chunks[:16])
            num_map = {i + 1: type("R", (), {"id": c.id, "document_id": c.document_id, "label": c.label, "content": c.content,
                                             "locator": c.locator})() for i, c in enumerate(refs)}
            system = ("You create high-quality study flashcards grounded in sources. Each card tests ONE idea. "
                      "The front is a clear question or prompt; the back is a concise answer from the source. "
                      "Use valid source_ids only. Return only valid JSON.")
            user = f"""Create {count} flashcards.
SOURCES:
{_chunks_for_plan([type("R", (), {"label": getattr(c, "label", "Source"), "content": getattr(c, "content", "")})() for c in refs], 6000)}
VALID SOURCE IDS: 1..{len(refs)}
Return JSON: {{"cards":[{{"front":"...","back":"...","concept":"...","source_ids":[1]}}]}}"""
            try:
                data = await require_json([{"role": "system", "content": system}, {"role": "user", "content": user}], temperature=0.3)
                raw_cards = data.get("cards") if isinstance(data, dict) else data
                cards = []
                for c in raw_cards or []:
                    nc = _normalize_flashcard(c, num_map)
                    if nc:
                        cards.append(nc)
                if cards:
                    return cards[:count], "ai", f"Generated with Ollama ({status['model']}) from your source chunks."
                if prefer == "ollama":
                    raise AIUnavailable("The model returned no usable flashcards.")
            except (AIUnavailable, AIOutputError) as exc:
                if prefer == "ollama":
                    raise AIUnavailable(f"AI flashcard generation failed: {exc}") from exc
        elif prefer == "ollama":
            raise AIUnavailable(status["message"])
    cards = make_flashcards(chunks, count=count)
    return cards, "extractive", "Built with the local extractive card builder (no LLM used). Each card quotes a source sentence."


def add_card(db, user_id: str, deck_id: str, front: str, back: str, *, concept: str = "", source: dict | None = None) -> Flashcard:
    source = source or {}
    card = Flashcard(deck_id=deck_id, user_id=user_id, front=front, back=back, concept=concept,
                     source_chunk_id=source.get("chunk_id") or source.get("source_chunk_id"),
                     source_label=source.get("label") or source.get("source_label") or "",
                     source_quote=source.get("quote") or source.get("source_quote") or "")
    db.add(card)
    db.flush()
    db.add(ReviewSchedule(flashcard_id=card.id, user_id=user_id, due_at=utcnow()))
    return card


def create_deck(db, user_id: str, title: str, cards: list[dict], *, description: str = "", course_id: str | None = None,
                document_id: str | None = None, mode: str = "extractive", book_title: str | None = None,
                book_id: str | None = None) -> FlashcardDeck:
    if book_title:
        prefix = "AI-generated (Ollama). " if mode == "ai" else "Extractive (no LLM). "
        description = prefix + (description or "")
    deck = FlashcardDeck(user_id=user_id, title=title[:280], description=description[:500], course_id=course_id,
                         document_id=document_id)
    db.add(deck)
    db.flush()
    for c in cards:
        add_card(db, user_id, deck.id, c["front"], c["back"], concept=c.get("concept", ""), source=c)
    return deck


def apply_review(schedule: ReviewSchedule, rating: str) -> ReviewSchedule:
    """SM-2 style scheduler. Hard resets to 1 day; Medium/Easy grow the interval."""
    rating = (rating or "").lower()
    if rating not in ("hard", "medium", "easy"):
        raise ValueError("Rating must be easy, medium or hard.")
    quality = {"hard": 2, "medium": 4, "easy": 5}[rating]
    ease = schedule.ease_factor or 2.5
    reps = schedule.repetitions or 0
    interval = schedule.interval_days or 0.0
    if quality < 3:
        reps = 0
        interval = 1.0
        schedule.lapses = (schedule.lapses or 0) + 1
        ease = max(1.3, ease - 0.2)
        schedule.mastery = max(0, (schedule.mastery or 0) - 1)
    else:
        if reps == 0:
            interval = 1.0
        elif reps == 1:
            interval = 3.0
        else:
            interval = max(1.0, round(interval * ease, 1))
        reps += 1
        ease = ease + (0.1 if quality == 5 else 0.0) - (0.15 if quality == 4 and reps > 1 else 0.0)
        ease = max(1.3, min(3.2, ease))
        if quality == 5:
            schedule.mastery = min(5, (schedule.mastery or 0) + 1)
        elif (schedule.mastery or 0) == 0:
            schedule.mastery = 1
    schedule.ease_factor = round(ease, 2)
    schedule.interval_days = float(interval)
    schedule.repetitions = reps
    now = utcnow()
    schedule.due_at = now + timedelta(days=interval)
    schedule.last_reviewed_at = now
    schedule.last_rating = rating
    return schedule
