from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Course, Document, Flashcard, FlashcardDeck, Lesson, ReviewSchedule, User
from ..schemas import CardCreateBody, CardUpdateBody, DeckCreateBody, DeckGenerateBody, ReviewBody
from ..serializers import deck_out
from ..services.activity import log_activity
from ..services.ai import AIOutputError, AIUnavailable
from ..services.flashcards import add_card, apply_review, build_cards, create_deck
from ..services.quizzes import gather_chunks

router = APIRouter(tags=["flashcards"])


@router.get("/decks")
def list_decks(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    decks = db.scalars(select(FlashcardDeck).where(FlashcardDeck.user_id == user.id).order_by(FlashcardDeck.created_at.desc())).all()
    return {"decks": [deck_out(db, d, user.id) for d in decks]}


@router.post("/decks", status_code=201)
def create_empty_deck(body: DeckCreateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    deck = FlashcardDeck(user_id=user.id, title=body.title.strip()[:280], description=body.description.strip()[:500])
    db.add(deck)
    db.commit()
    db.refresh(deck)
    return deck_out(db, deck, user.id)


@router.post("/decks/generate", status_code=201)
async def generate_deck(body: DeckGenerateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not (body.course_id or body.document_id or body.lesson_id):
        raise HTTPException(status_code=422, detail="Choose a course, lesson or document for the flashcards.")
    if body.mode not in ("auto", "ollama", "extractive"):
        raise HTTPException(status_code=422, detail="Mode must be auto, ollama or extractive.")
    chunks = gather_chunks(db, user.id, course_id=body.course_id, lesson_id=body.lesson_id, document_id=body.document_id)
    if not chunks:
        raise HTTPException(status_code=409, detail="No processed source text was found. Import or process a document first.")
    title = (body.title or "").strip()
    if not title:
        if body.lesson_id:
            l = db.get(Lesson, body.lesson_id)
            title = f"{l.title if l else 'Lesson'} — Flashcards"
        elif body.course_id:
            c = db.get(Course, body.course_id)
            title = f"{c.title if c else 'Course'} — Flashcards"
        else:
            d = db.get(Document, body.document_id)
            title = f"{d.title if d else 'Document'} — Flashcards"
    try:
        cards, mode, note = await build_cards(chunks, count=body.count, prefer=body.mode)
    except AIUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIOutputError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if not cards:
        raise HTTPException(status_code=409, detail="Not enough readable text to create flashcards.")
    deck = create_deck(db, user.id, title, cards, description=note, course_id=body.course_id, document_id=body.document_id, mode=mode)
    db.commit()
    db.refresh(deck)
    return deck_out(db, deck, user.id)


def _owned_deck(db, deck_id: str, user: User) -> FlashcardDeck:
    deck = db.get(FlashcardDeck, deck_id)
    if not deck or deck.user_id != user.id:
        raise HTTPException(status_code=404, detail="Deck not found.")
    return deck


@router.get("/decks/{deck_id}")
def get_deck(deck_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return deck_out(db, _owned_deck(db, deck_id, user), user.id)


@router.patch("/decks/{deck_id}")
def update_deck(deck_id: str, body: DeckCreateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    deck = _owned_deck(db, deck_id, user)
    deck.title = body.title.strip()[:280]
    deck.description = body.description.strip()[:500]
    db.commit()
    return deck_out(db, deck, user.id)


@router.delete("/decks/{deck_id}")
def delete_deck(deck_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    deck = _owned_deck(db, deck_id, user)
    db.delete(deck)
    db.commit()
    return {"ok": True}


@router.post("/decks/{deck_id}/cards", status_code=201)
def create_card(deck_id: str, body: CardCreateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    deck = _owned_deck(db, deck_id, user)
    card = add_card(db, user.id, deck.id, body.front.strip(), body.back.strip(), concept=body.concept.strip()[:160],
                    source={"source_label": body.source_label.strip()[:300], "source_quote": ""})
    db.commit()
    db.refresh(card)
    out = deck_out(db, deck, user.id)
    return next((c for c in out["cards"] if c["id"] == card.id), None)


def _owned_card(db, card_id: str, user: User) -> Flashcard:
    card = db.get(Flashcard, card_id)
    if not card or card.user_id != user.id:
        raise HTTPException(status_code=404, detail="Flashcard not found.")
    return card


@router.patch("/cards/{card_id}")
def update_card(card_id: str, body: CardUpdateBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    card = _owned_card(db, card_id, user)
    if body.front is not None:
        if not body.front.strip():
            raise HTTPException(status_code=422, detail="Front cannot be empty.")
        card.front = body.front.strip()[:1000]
    if body.back is not None:
        if not body.back.strip():
            raise HTTPException(status_code=422, detail="Back cannot be empty.")
        card.back = body.back.strip()[:4000]
    if body.concept is not None:
        card.concept = body.concept.strip()[:160]
    db.commit()
    return {"id": card.id, "front": card.front, "back": card.back, "concept": card.concept, "deck_id": card.deck_id}


@router.delete("/cards/{card_id}")
def delete_card(card_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    card = _owned_card(db, card_id, user)
    db.delete(card)
    db.commit()
    return {"ok": True}


@router.get("/flashcards/due")
def due_cards(limit: int = 30, deck_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.utcnow()
    stmt = (select(Flashcard).join(ReviewSchedule, ReviewSchedule.flashcard_id == Flashcard.id)
            .where(Flashcard.user_id == user.id, ReviewSchedule.due_at <= now))
    if deck_id:
        stmt = stmt.where(Flashcard.deck_id == deck_id)
    cards = db.scalars(stmt.order_by(ReviewSchedule.due_at).limit(max(1, min(100, limit)))).all()
    total_due = 0
    count_stmt = (select(func.count()).select_from(Flashcard)
                  .join(ReviewSchedule, ReviewSchedule.flashcard_id == Flashcard.id)
                  .where(Flashcard.user_id == user.id, ReviewSchedule.due_at <= now))
    if deck_id:
        count_stmt = count_stmt.where(Flashcard.deck_id == deck_id)
    total_due = db.scalar(count_stmt) or 0
    seen_decks = {}
    out = []
    for c in cards:
        deck = seen_decks.get(c.deck_id) or db.get(FlashcardDeck, c.deck_id)
        seen_decks[c.deck_id] = deck
        s = c.schedule
        out.append({"id": c.id, "deck_id": c.deck_id, "deck_title": deck.title if deck else "", "front": c.front, "back": c.back,
                    "concept": c.concept or "", "source_label": c.source_label or "", "source_quote": c.source_quote or "",
                    "schedule": {"due_at": s.due_at.isoformat() + "Z" if s else None, "interval_days": s.interval_days if s else 0,
                                 "ease_factor": s.ease_factor if s else 2.5, "repetitions": s.repetitions if s else 0,
                                 "mastery": s.mastery if s else 0, "last_rating": s.last_rating if s else None}})
    return {"due": out, "total_due": total_due}


@router.post("/flashcards/{card_id}/review")
def review_card(card_id: str, body: ReviewBody, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    card = _owned_card(db, card_id, user)
    schedule = db.scalar(select(ReviewSchedule).where(ReviewSchedule.flashcard_id == card.id))
    if not schedule:
        schedule = ReviewSchedule(flashcard_id=card.id, user_id=user.id)
        db.add(schedule)
        db.flush()
    try:
        apply_review(schedule, body.rating)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    log_activity(db, user.id, "review", 0.5, ref_id=card.id)
    db.commit()
    return {"card_id": card.id, "rating": schedule.last_rating, "mastery": schedule.mastery,
            "interval_days": schedule.interval_days, "ease_factor": schedule.ease_factor,
            "repetitions": schedule.repetitions, "lapses": schedule.lapses,
            "due_at": schedule.due_at.isoformat() + "Z"}
