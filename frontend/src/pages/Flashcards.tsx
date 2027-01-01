import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, CheckCircle2, ChevronLeft, ChevronRight, Download, Layers, Plus, RotateCcw, Trash2 } from 'lucide-react'
import { api, download, errMsg } from '../api'
import { EmptyState, ErrorNote, Loading, Modal, ProgressBar, timeAgo, useToast } from '../ui'

const RATINGS = [
  { id: 'hard', label: 'Hard again', hint: 'Show me soon', cls: 'btn btn-clay' },
  { id: 'medium', label: 'Good', hint: 'I remembered it', cls: 'btn btn-accent' },
  { id: 'easy', label: 'Easy', hint: 'I know this well', cls: 'btn btn-olive' },
]

export default function Flashcards() {
  const [params, setParams] = useSearchParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [decks, setDecks] = useState<any[] | null>(null)
  const [due, setDue] = useState<any[] | null>(null)
  const [totalDue, setTotalDue] = useState(0)
  const [deckId, setDeckId] = useState<string>(params.get('deck') || '')
  const [view, setView] = useState<'review' | 'manage'>('review')
  const [error, setError] = useState('')
  const [flipped, setFlipped] = useState(false)
  const [queue, setQueue] = useState<any[]>([])
  const [index, setIndex] = useState(0)
  const [reviewed, setReviewed] = useState(0)
  const [rating, setRating] = useState(false)
  const [newOpen, setNewOpen] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [cardFront, setCardFront] = useState('')
  const [cardBack, setCardBack] = useState('')
  const [cardBusy, setCardBusy] = useState(false)
  const [busy, setBusy] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const [d, dueRes] = await Promise.all([
        api('/api/decks'),
        api(`/api/flashcards/due?limit=60${deckId ? `&deck_id=${deckId}` : ''}`),
      ])
      setDecks(d.decks)
      setDue(dueRes.due)
      setTotalDue(dueRes.total_due)
      if (deckId && !d.decks.some((x: any) => x.id === deckId)) {
        // Deck missing (deleted or wrong link) — fall back to all decks.
        setDeckId('')
        setParams({}, { replace: true })
      }
    } catch (e) { setError(errMsg(e)) }
  }, [deckId, setParams])

  useEffect(() => { load() }, [load])

  const activeDeck = useMemo(() => (decks || []).find((d) => d.id === deckId) || null, [decks, deckId])

  // Start a review session whenever the due queue changes.
  useEffect(() => {
    setQueue(due || [])
    setIndex(0)
    setFlipped(false)
    setReviewed(0)
  }, [due])

  const pickDeck = (id: string) => {
    setDeckId(id)
    setView('review')
    setParams(id ? { deck: id } : {}, { replace: true })
  }

  if (error && !decks) return <div><ErrorNote message={error} onRetry={load} /></div>
  if (!decks) return <Loading label="Loading your flashcards…" />

  const current = queue[index]
  const allDecksDue = (decks || []).reduce((n, d) => n + (d.due_count || 0), 0)

  const rate = async (r: string) => {
    if (!current || rating) return
    setRating(true)
    try {
      await api(`/api/flashcards/${current.id}/review`, { method: 'POST', body: { rating: r } })
      setReviewed((n) => n + 1)
      setFlipped(false)
      setIndex((i) => i + 1)
    } catch (e) { toast(errMsg(e), 'error') } finally { setRating(false) }
  }

  const createDeck = async () => {
    if (newTitle.trim().length < 1) return toast('Give the deck a title.', 'error')
    setBusy('new')
    try {
      const deck = await api('/api/decks', { method: 'POST', body: { title: newTitle.trim(), description: newDesc.trim() } })
      toast('Deck created.')
      setNewOpen(false); setNewTitle(''); setNewDesc('')
      pickDeck(deck.id); setView('manage')
      await load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const deleteDeck = async (deck: any) => {
    if (!confirm(`Delete deck "${deck.title}" and its ${deck.card_count} cards?`)) return
    try {
      await api(`/api/decks/${deck.id}`, { method: 'DELETE' })
      toast('Deck deleted.')
      if (deckId === deck.id) pickDeck('')
      await load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const addCard = async () => {
    if (!activeDeck) return
    if (!cardFront.trim() || !cardBack.trim()) return toast('Add both the front and the back of the card.', 'error')
    setCardBusy(true)
    try {
      await api(`/api/decks/${activeDeck.id}/cards`, { method: 'POST', body: { front: cardFront.trim(), back: cardBack.trim() } })
      setCardFront(''); setCardBack('')
      toast('Card added.')
      await load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setCardBusy(false) }
  }

  const deleteCard = async (card: any) => {
    if (!confirm('Delete this card?')) return
    try {
      await api(`/api/cards/${card.id}`, { method: 'DELETE' })
      await load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const exportAnki = async (deck: any) => {
    try {
      await download(`/api/exports/decks/${deck.id}/anki`, `${deck.title}-anki.txt`)
      toast('Anki file downloaded. Import it in Anki with tab separator.')
    } catch (e) { toast(errMsg(e), 'error') }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Flashcards</h1>
          <p>Review cards due today with spaced repetition, or manage your decks.</p>
        </div>
        <div className="page-head-actions">
          <div className="tabs">
            <button className={`tab ${view === 'review' ? 'active' : ''}`} onClick={() => setView('review')}>Review</button>
            <button className={`tab ${view === 'manage' ? 'active' : ''}`} onClick={() => setView('manage')}>Manage decks</button>
          </div>
          <button className="btn btn-primary" onClick={() => setNewOpen(true)}><Plus size={17} /> New deck</button>
        </div>
      </div>

      <div className="cat-row">
        <button className={`pill ${!deckId ? 'active' : ''}`} onClick={() => pickDeck('')}>All decks {allDecksDue > 0 ? `· ${allDecksDue} due` : ''}</button>
        {decks.map((d) => (
          <button key={d.id} className={`pill ${deckId === d.id ? 'active' : ''}`} onClick={() => pickDeck(d.id)}>{d.title} {d.due_count > 0 ? `· ${d.due_count} due` : ''}</button>
        ))}
      </div>

      {decks.length === 0 ? (
        <EmptyState icon={<Layers size={42} />} title="No decks yet" text="Build flashcards from a course or a lesson, or create an empty deck and add your own cards."
          action={<div className="row" style={{ justifyContent: 'center' }}><button className="btn btn-outline" onClick={() => setNewOpen(true)}><Plus size={16} /> New deck</button><Link className="btn btn-primary" to="/library">Open a course</Link></div>} />
      ) : view === 'review' ? (
        <div style={{ maxWidth: 720, margin: '0 auto' }}>
          {activeDeck && (
            <div className="card card-pad-sm" style={{ marginBottom: '.9rem' }}>
              <div className="row-between">
                <div><strong>{activeDeck.title}</strong><div className="muted" style={{ fontSize: '.82rem' }}>{activeDeck.card_count} cards · mastery {Math.round(activeDeck.mastery_percent)}% · {activeDeck.due_count} due</div></div>
                <div style={{ width: 160 }}><ProgressBar percent={activeDeck.mastery_percent} tone="gold" /></div>
              </div>
            </div>
          )}

          {current ? (
            <>
              <div className="row-between" style={{ marginBottom: '.5rem' }}>
                <small className="muted" style={{ fontWeight: 700 }}>Card {index + 1} of {queue.length} due{totalDue > queue.length ? ` (${totalDue} total due)` : ''}</small>
                <small className="muted">{reviewed} reviewed this session</small>
              </div>
              <div className={`flashcard ${flipped ? 'flipped' : ''}`} onClick={() => setFlipped((f) => !f)} role="button" tabIndex={0} aria-label="Flashcard. Click to flip."
                onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setFlipped((f) => !f) } }}>
                <div className="flashcard-inner">
                  <div className="flashcard-face flashcard-front">
                    {current.concept && <span className="badge badge-soft" style={{ marginBottom: '.6rem' }}>{current.concept}</span>}
                    <div className="card-text">{current.front}</div>
                    <small className="muted" style={{ marginTop: '.9rem' }}>Tap the card to see the answer</small>
                    {current.deck_title && <small className="muted" style={{ marginTop: '.2rem', fontSize: '.72rem' }}>{current.deck_title}</small>}
                  </div>
                  <div className="flashcard-face flashcard-back">
                    <div className="card-text small">{current.back}</div>
                    {current.source_label && <small className="muted" style={{ marginTop: '.7rem' }}>Source: {current.source_label}</small>}
                  </div>
                </div>
              </div>
              {flipped ? (
                <div className="rate-row">
                  {RATINGS.map((r) => (
                    <button key={r.id} className={`${r.cls}`} style={{ flexDirection: 'column', gap: 0, padding: '.6rem .4rem', borderRadius: 16 }} onClick={() => rate(r.id)} disabled={rating} title={r.hint}>
                      <strong>{r.label}</strong>
                      <small style={{ fontWeight: 600, opacity: .85, fontSize: '.72rem' }}>{r.hint}</small>
                    </button>
                  ))}
                </div>
              ) : (
                <button className="btn btn-primary btn-block btn-lg" onClick={() => setFlipped(true)}>Show answer</button>
              )}
              <div className="row" style={{ justifyContent: 'space-between', marginTop: '.8rem' }}>
                <button className="btn btn-ghost btn-sm" onClick={() => { setIndex(Math.max(0, index - 1)); setFlipped(false) }} disabled={index === 0}><ChevronLeft size={15} /> Previous card</button>
                <button className="btn btn-ghost btn-sm" onClick={() => { setIndex(Math.min(queue.length - 1, index + 1)); setFlipped(false) }} disabled={index >= queue.length - 1}>Skip for now <ChevronRight size={15} /></button>
              </div>
            </>
          ) : (
            <div className="card score-hero">
              {reviewed > 0 ? (
                <>
                  <CheckCircle2 size={46} color="#78916C" />
                  <h2 style={{ marginTop: '.4rem' }}>Session complete!</h2>
                  <p className="muted">You reviewed {reviewed} card{reviewed === 1 ? '' : 's'}. {totalDue > 0 ? `${totalDue} more are still due.` : 'No cards are due right now.'}</p>
                  <button className="btn btn-primary" onClick={load}><RotateCcw size={16} /> Refresh due cards</button>
                </>
              ) : (
                <>
                  <CheckCircle2 size={46} color="#78916C" />
                  <h2 style={{ marginTop: '.4rem' }}>{totalDue === 0 ? 'All caught up!' : 'No cards to review'}</h2>
                  <p className="muted">{totalDue === 0 ? 'Nothing is due right now. Come back when the next review is scheduled, or add cards in Manage decks.' : 'This deck has no cards due. Try All decks.'}</p>
                  <div className="row" style={{ justifyContent: 'center' }}>
                    {activeDeck && <button className="btn btn-primary" onClick={() => setView('manage')}>Manage this deck</button>}
                    {deckId && <button className="btn btn-outline" onClick={() => pickDeck('')}>All decks</button>}
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="stack">
          {activeDeck ? (
            <>
              <div className="row-between">
                <button className="btn btn-ghost btn-sm" onClick={() => pickDeck('')}><ArrowLeft size={15} /> All decks</button>
                <div className="row">
                  <button className="btn btn-outline btn-sm" onClick={() => exportAnki(activeDeck)}><Download size={15} /> Export for Anki</button>
                  <button className="btn btn-danger btn-sm" onClick={() => deleteDeck(activeDeck)}><Trash2 size={15} /> Delete deck</button>
                </div>
              </div>
              <div className="card">
                <h2 style={{ marginBottom: '.2rem' }}>{activeDeck.title}</h2>
                {activeDeck.description && <p className="muted">{activeDeck.description}</p>}
                <div className="row">
                  <span className="badge badge-soft">{activeDeck.card_count} cards</span>
                  <span className="badge badge-soft">{activeDeck.due_count} due</span>
                  <span className="badge badge-ok">Mastery {Math.round(activeDeck.mastery_percent)}%</span>
                </div>
              </div>
              <div className="card">
                <h3>Add a card</h3>
                <div className="grid grid-2">
                  <div className="field"><label htmlFor="card-front">Front (question)</label><textarea id="card-front" className="input" value={cardFront} onChange={(e) => setCardFront(e.target.value)} placeholder="What is…?" /></div>
                  <div className="field"><label htmlFor="card-back">Back (answer)</label><textarea id="card-back" className="input" value={cardBack} onChange={(e) => setCardBack(e.target.value)} placeholder="The answer…" /></div>
                </div>
                <button className="btn btn-primary btn-sm" onClick={addCard} disabled={cardBusy}>{cardBusy ? 'Adding…' : <><Plus size={15} /> Add card</>}</button>
              </div>
              <div className="card">
                <h3>Cards in this deck</h3>
                {activeDeck.cards.length === 0 ? <p className="muted" style={{ margin: 0 }}>No cards yet. Add one above, or generate a deck from a course or lesson.</p> : (
                  <div className="stack-sm">
                    {activeDeck.cards.map((c: any) => (
                      <div key={c.id} className="concept-card" style={{ marginBottom: 0 }}>
                        <div className="row-between" style={{ alignItems: 'flex-start' }}>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <strong style={{ display: 'block', fontSize: '.94rem' }}>{c.front}</strong>
                            <div style={{ fontSize: '.9rem' }}>{c.back}</div>
                            <div className="muted" style={{ fontSize: '.76rem', marginTop: '.25rem' }}>
                              {c.concept ? `${c.concept} · ` : ''}{c.due ? 'Due now' : c.schedule?.due_at ? `Next review ${timeAgo(c.schedule?.due_at) ? '' : ''}${new Date(c.schedule.due_at).toLocaleDateString()}` : 'Scheduled'} · mastery {c.mastery}/5{c.schedule?.last_rating ? ` · last rated ${c.schedule.last_rating}` : ''}
                            </div>
                          </div>
                          <button className="icon-btn" onClick={() => deleteCard(c)} aria-label="Delete card" style={{ color: '#b96858' }}><Trash2 size={15} /></button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : (
            <div className="grid grid-3">
              {decks.map((d) => (
                <div key={d.id} className="card deck-card">
                  <div className="row-between">
                    <div className="row"><span className="lesson-state"><Layers size={17} /></span><div><strong>{d.title}</strong><div className="muted" style={{ fontSize: '.78rem' }}>{d.card_count} cards · {d.due_count} due</div></div></div>
                  </div>
                  <ProgressBar percent={d.mastery_percent} tone="gold" />
                  <small className="muted">Mastery {Math.round(d.mastery_percent)}%</small>
                  <div className="row" style={{ marginTop: '.4rem' }}>
                    <button className="btn btn-primary btn-sm" onClick={() => pickDeck(d.id)}>Open deck</button>
                    <button className="btn btn-outline btn-sm" onClick={() => { pickDeck(d.id); setView('manage') }}>Manage</button>
                    <button className="icon-btn" title="Export for Anki" onClick={() => exportAnki(d)}><Download size={15} /></button>
                    <button className="icon-btn" title="Delete deck" onClick={() => deleteDeck(d)} style={{ color: '#b96858' }}><Trash2 size={15} /></button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <Modal open={newOpen} onClose={() => setNewOpen(false)} title="New flashcard deck">
        <div className="field"><label htmlFor="deck-title">Title</label><input id="deck-title" className="input" value={newTitle} onChange={(e) => setNewTitle(e.target.value)} placeholder="e.g. Biology formulas" maxLength={280} /></div>
        <div className="field"><label htmlFor="deck-desc">Description (optional)</label><input id="deck-desc" className="input" value={newDesc} onChange={(e) => setNewDesc(e.target.value)} placeholder="What is this deck for?" maxLength={500} /></div>
        <button className="btn btn-primary btn-block" onClick={createDeck} disabled={busy === 'new'}>{busy === 'new' ? 'Creating…' : 'Create deck'}</button>
        <p className="muted" style={{ fontSize: '.82rem', marginTop: '.6rem', marginBottom: 0 }}>To fill a deck from your material, open a course or a lesson and choose “Build flashcards” or “Make flashcards”.</p>
      </Modal>
    </div>
  )
}
