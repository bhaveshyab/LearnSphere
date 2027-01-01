import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, BookOpen, Bookmark, Check, ExternalLink, FolderPlus, Heart, MessageCircleQuestion, PenLine, Play, Sparkles, Star, Trash2, X,
} from 'lucide-react'
import { api, errMsg } from '../../api'
import { EmptyState, ErrorNote, Loading, Modal, useToast } from '../../ui'
import {
  AccessBadge, BookBadges, BookCard, BookCover, BookRatingSource, ReaderModeBadge, ShelfStatusSelect, Stars, tintFor,
} from './shared'

const ASK_MODES = [
  { id: 'ask', label: 'Ask' },
  { id: 'explain', label: 'Analyse' },
  { id: 'discussion', label: 'Think deeper' },
]

function AiCitations({ citations }: { citations?: any[] }) {
  if (!citations?.length) return null
  return (
    <div className="ai-citations">
      <div className="rec-eyebrow">Passages from the book</div>
      {citations.map((c, i) => (
        <blockquote key={i} className="source-quote">
          {c.quote}
          <footer className="muted" style={{ fontStyle: 'normal', marginTop: '.25rem', fontSize: '.78rem' }}>
            {c.chapter_title || c.label || 'Book'}{c.page_number ? ` · page ${c.page_number}` : ''}
          </footer>
        </blockquote>
      ))}
    </div>
  )
}

function StarPicker({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  return (
    <div className="star-picker" role="radiogroup" aria-label="Rating">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" className="star-btn" aria-label={`${n} star${n === 1 ? '' : 's'}`} aria-checked={value === n} role="radio" onClick={() => onChange(n)}>
          <Star size={26} fill={n <= value ? '#D49B53' : 'none'} color="#D49B53" strokeWidth={1.8} />
        </button>
      ))}
    </div>
  )
}

export default function BookDetail() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [data, setData] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [tab, setTab] = useState<'about' | 'reviews' | 'preview' | 'assistant'>('about')
  const [collections, setCollections] = useState<any[]>([])
  const [collOpen, setCollOpen] = useState(false)
  const [newColl, setNewColl] = useState('')
  const [reviewRating, setReviewRating] = useState(5)
  const [reviewTitle, setReviewTitle] = useState('')
  const [reviewBody, setReviewBody] = useState('')
  const [reviewSpoilers, setReviewSpoilers] = useState(false)
  const [showSpoilers, setShowSpoilers] = useState<Record<string, boolean>>({})

  // AI assistant state
  const [chapters, setChapters] = useState<any[]>([])
  const [chapterId, setChapterId] = useState('')
  const [askQ, setAskQ] = useState('')
  const [askMode, setAskMode] = useState('ask')
  const [askResult, setAskResult] = useState<any | null>(null)
  const [aiBusy, setAiBusy] = useState('')
  const [aiError, setAiError] = useState('')
  const [summary, setSummary] = useState<any | null>(null)
  const [passage, setPassage] = useState('')
  const [explanation, setExplanation] = useState<any | null>(null)
  const [discussion, setDiscussion] = useState<any | null>(null)
  const [studyResult, setStudyResult] = useState<any | null>(null)
  const [studyCount, setStudyCount] = useState(6)

  const load = useCallback(() => {
    setError('')
    api(`/api/books/${id}`).then((d) => {
      setData(d)
      if (d.my_review) {
        setReviewRating(d.my_review.rating)
        setReviewTitle(d.my_review.title || '')
        setReviewBody(d.my_review.body || '')
        setReviewSpoilers(!!d.my_review.contains_spoilers)
      }
    }).catch((e) => setError(errMsg(e)))
  }, [id])

  useEffect(() => { load() }, [load])

  const loadChapters = useCallback(async () => {
    if (chapters.length) return
    try {
      const c = await api(`/api/books/${id}/content`)
      setChapters((c.chapters || []).map((x: any) => ({ id: x.id, title: x.title, page_number: x.page_number })))
    } catch {
      /* AI endpoints will retry preparing the book; chapter picker stays empty until then. */
    }
  }, [id, chapters.length])

  useEffect(() => {
    if (tab === 'assistant' && data?.can_read_in_app) loadChapters()
  }, [tab, data, loadChapters])

  const setStatus = async (status: string) => {
    if (!status) return
    setBusy('shelf')
    try {
      const res = await api(`/api/books/${id}/shelf`, { method: 'PUT', body: { status } })
      toast(`Moved to “${status.replace(/_/g, ' ')}”.`)
      setData((d: any) => d ? { ...d, shelf_status: res.shelf_status, is_favourite: res.is_favourite, collections: res.shelf_status ? d.collections : [] } : d)
      if (!data?.collections?.length) api(`/api/books/${id}`).then((fresh) => setData(fresh)).catch(() => undefined)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const toggleFav = async () => {
    setBusy('fav')
    try {
      const res = await api(`/api/books/${id}/shelf`, { method: 'PUT', body: { is_favourite: !data.is_favourite } })
      toast(res.is_favourite ? 'Added to favourites.' : 'Removed from favourites.')
      setData((d: any) => ({ ...d, is_favourite: res.is_favourite, shelf_status: res.shelf_status }))
      if (!data.collections?.length) api(`/api/books/${id}`).then((fresh) => setData(fresh)).catch(() => undefined)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const removeFromShelf = async () => {
    setBusy('remove')
    try {
      await api(`/api/books/${id}/shelf`, { method: 'DELETE' })
      toast('Removed from your bookshelf.')
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const openCollections = async () => {
    setCollOpen(true)
    try {
      const [all, fresh] = await Promise.all([api('/api/books/collections'), api(`/api/books/${id}`)])
      setCollections(all.collections || [])
      setData(fresh)
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const createCollection = async () => {
    if (newColl.trim().length < 1) return
    try {
      const c = await api('/api/books/collections', { method: 'POST', body: { name: newColl.trim() } })
      setNewColl('')
      setCollections((prev) => [c, ...prev])
      toast('Collection created.')
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const toggleCollection = async (coll: any) => {
    const has = (data.collection_ids || []).includes(coll.id)
    try {
      if (has) await api(`/api/books/collections/${coll.id}/books/${id}`, { method: 'DELETE' })
      else await api(`/api/books/collections/${coll.id}/books`, { method: 'POST', body: { book_id: id } })
      const fresh = await api(`/api/books/${id}`)
      setData(fresh)
      setCollections((prev) => prev.map((c) => c.id === coll.id ? { ...c, book_count: Math.max(0, (c.book_count || 0) + (has ? -1 : 1)) } : c))
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const saveReview = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy('review')
    try {
      await api(`/api/books/${id}/review`, { method: 'PUT', body: { rating: reviewRating, title: reviewTitle, body: reviewBody, contains_spoilers: reviewSpoilers } })
      toast('Your review was saved.')
      load()
    } catch (err) { toast(errMsg(err), 'error') } finally { setBusy('') }
  }

  const deleteReview = async () => {
    setBusy('review')
    try {
      await api(`/api/books/${id}/review`, { method: 'DELETE' })
      toast('Review deleted.')
      load()
    } catch (err) { toast(errMsg(err), 'error') } finally { setBusy('') }
  }

  // ---- AI actions ----
  const aiAsk = async (question: string, mode: string) => {
    const q = question.trim()
    if (!q) return
    setAiBusy('ask'); setAiError('')
    try {
      const res = await api(`/api/books/${id}/ai/ask`, { method: 'POST', body: { question: q, mode, chapter_id: chapterId || undefined } })
      setAskResult(res)
    } catch (e) { setAiError(errMsg(e)) } finally { setAiBusy('') }
  }

  const aiSummarize = async () => {
    setAiBusy('summary'); setAiError('')
    try {
      const res = await api(`/api/books/${id}/ai/summary`, { method: 'POST', body: { chapter_id: chapterId || undefined } })
      setSummary(res)
      if (!chapters.length && data?.can_read_in_app) loadChapters()
    } catch (e) { setAiError(errMsg(e)) } finally { setAiBusy('') }
  }

  const aiExplain = async () => {
    if (passage.trim().length < 10) { setAiError('Paste or select a passage of at least 10 characters to explain.'); return }
    setAiBusy('explain'); setAiError('')
    try {
      const res = await api(`/api/books/${id}/ai/explain`, { method: 'POST', body: { passage: passage.trim(), chapter_id: chapterId || undefined } })
      setExplanation(res)
    } catch (e) { setAiError(errMsg(e)) } finally { setAiBusy('') }
  }

  const aiDiscussion = async () => {
    setAiBusy('discussion'); setAiError('')
    try {
      const res = await api(`/api/books/${id}/ai/discussion`, { method: 'POST', body: { chapter_id: chapterId || undefined, count: 6 } })
      setDiscussion(res)
    } catch (e) { setAiError(errMsg(e)) } finally { setAiBusy('') }
  }

  const aiStudy = async (kind: 'flashcards' | 'quiz') => {
    setAiBusy(kind); setAiError(''); setStudyResult(null)
    try {
      const res = await api(`/api/books/${id}/ai/${kind}`, { method: 'POST', body: { chapter_id: chapterId || undefined, count: studyCount, passage: passage.trim() ? passage.trim() : undefined } })
      setStudyResult({ kind, data: res })
      toast(kind === 'flashcards' ? 'Flashcard deck created.' : 'Quiz created.')
    } catch (e) { setAiError(errMsg(e)) } finally { setAiBusy('') }
  }

  if (error && !data) return <div className="stack"><ErrorNote message={error} onRetry={load} /><Link to="/books" className="btn btn-ghost btn-sm">Back to Books</Link></div>
  if (!data) return <Loading label="Opening the book…" />

  const rating = data.rating ?? data.external_rating
  const canRead = !!data.can_read_in_app
  const isStarted = (data.progress_percent || 0) > 0 || data.shelf_status === 'reading'
  const tint = tintFor(data.title || '')

  return (
    <div className="book-detail">
      <Link to="/books" className="btn btn-ghost btn-sm" style={{ marginBottom: '.5rem' }}><ArrowLeft size={15} /> Books &amp; Reading</Link>

      <section className="book-detail-hero" style={{ background: `linear-gradient(135deg, #FFFDF8 0%, #F3E7D5 60%, ${tint}33 100%)` }}>
        <div className="book-detail-cover"><BookCover book={data} size="lg" /></div>
        <div className="book-detail-info">
          <div className="row" style={{ gap: '.35rem' }}>
            <BookBadges book={data} />
            <AccessBadge book={data} />
            <span className="badge badge-soft">{data.category_name}</span>
          </div>
          <h1>{data.title}</h1>
          <p className="book-detail-author">by <strong>{data.author}</strong></p>
          <div className="row" style={{ margin: '.5rem 0' }}>
            <Stars value={rating} size={18} />
            {data.rating_count > 0 && <small className="muted">({data.rating_count} LearnSphere review{data.rating_count === 1 ? '' : 's'})</small>}
            {data.rating_count === 0 && data.external_rating && <small className="muted">Open Library ({data.external_rating_count || 0})</small>}
          </div>
          <BookRatingSource book={data} />
          <div className="book-meta-grid">
            <div><small>Publication year</small><strong>{data.publication_year || 'Unknown'}</strong></div>
            <div><small>Pages</small><strong>{data.page_count || '—'}</strong></div>
            <div><small>Language</small><strong>{(data.language || 'en').toUpperCase()}</strong></div>
            <div><small>Format</small><strong>{canRead ? (data.format || 'epub').toUpperCase() : 'External'}</strong></div>
          </div>

          {data.content_warnings?.length > 0 && (
            <div className="notice notice-clay" style={{ marginTop: '.6rem' }}>
              <strong>Content notes:</strong> {data.content_warnings.join(' · ')}
            </div>
          )}

          {isStarted && data.progress_percent > 0 && (
            <div style={{ marginTop: '.7rem' }}>
              <div className="progress-bar"><div className="progress-fill tone-olive" style={{ width: `${Math.min(100, data.progress_percent)}%` }} /></div>
              <small className="muted">{Math.round(data.progress_percent)}% read{data.current_page ? ` · page ${data.current_page}` : ''}</small>
            </div>
          )}

          <div className="book-detail-actions">
            {canRead ? (
              <Link to={`/books/${data.id}/read`} className="btn btn-primary btn-lg">
                {isStarted ? <><Play size={18} /> Continue reading</> : <><BookOpen size={18} /> Start reading</>}
              </Link>
            ) : (
              <>
                {data.borrow_url && <a href={data.borrow_url} target="_blank" rel="noreferrer" className="btn btn-primary btn-lg"><ExternalLink size={17} /> Borrow / view on Open Library</a>}
                {data.purchase_url && <a href={data.purchase_url} target="_blank" rel="noreferrer" className="btn btn-accent"><ExternalLink size={16} /> Buy at Bookshop.org</a>}
              </>
            )}
            <ShelfStatusSelect value={data.shelf_status} onChange={setStatus} busy={busy === 'shelf'} />
            <button className={`btn btn-outline ${data.is_favourite ? 'active-fav' : ''}`} onClick={toggleFav} disabled={busy === 'fav'}>
              <Heart size={17} fill={data.is_favourite ? '#B96858' : 'none'} color="#B96858" /> {data.is_favourite ? 'Favourite' : 'Favourite'}
            </button>
            {data.shelf_status && (
              <button className="btn btn-ghost btn-sm" onClick={openCollections}><FolderPlus size={15} /> Collections</button>
            )}
            {data.shelf_status && <button className="btn btn-ghost btn-sm" onClick={removeFromShelf} disabled={busy === 'remove'}><Trash2 size={14} /> Remove from shelf</button>}
          </div>
          {!canRead && (
            <p className="muted" style={{ fontSize: '.83rem', marginTop: '.5rem' }}>
              Copyrighted book. LearnSphere shows real catalog metadata and links to borrow or buy a legal copy. It does not host the full text.
            </p>
          )}
          {canRead && data.source === 'gutenberg' && (
            <p className="muted" style={{ fontSize: '.82rem', marginTop: '.5rem' }}>
              Public-domain text from Project Gutenberg. Full text downloads the first time you open the reader.
            </p>
          )}
          {data.source === 'admin' && canRead && (
            <p className="muted" style={{ fontSize: '.82rem', marginTop: '.5rem' }}>Uploaded by a LearnSphere admin. {data.rights_basis}</p>
          )}
        </div>
      </section>

      <div className="tabs" style={{ margin: '1.2rem 0 .9rem' }}>
        {([['about', 'About'], ['preview', 'Preview'], ['reviews', `Reviews (${data.review_summary?.count || 0})`], ['assistant', 'AI Book Assistant']] as const).map(([k, label]) => (
          <button key={k} className={`tab ${tab === k ? 'active' : ''}`} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>

      {tab === 'about' && (
        <div className="grid grid-2" style={{ alignItems: 'start' }}>
          <section className="card">
            <h3>About this book</h3>
            <p style={{ whiteSpace: 'pre-wrap' }}>{data.description || 'No description is available.'}</p>
            {data.tags?.length > 0 && (
              <div className="row" style={{ marginTop: '.6rem' }}>
                {data.tags.map((t: string) => <span key={t} className="pill" style={{ cursor: 'default' }}>{t}</span>)}
              </div>
            )}
            <hr className="divider" />
            <div className="kv"><span>Source</span><span>{data.source === 'gutenberg' ? 'Project Gutenberg' : data.source === 'openlibrary' ? 'Open Library' : data.source === 'admin' ? 'LearnSphere admin upload' : data.source}</span></div>
            <div className="kv"><span>Rights</span><span>{data.rights === 'public_domain' ? 'Public domain' : data.rights === 'licensed' ? 'Licensed / permission on file' : 'External (not hosted)'}</span></div>
            {data.source_url && <div className="kv"><span>Source page</span><span><a href={data.source_url} target="_blank" rel="noreferrer">View original record</a></span></div>}
            {data.borrow_url && <div className="kv"><span>Borrow</span><span><a href={data.borrow_url} target="_blank" rel="noreferrer">Open Library record</a></span></div>}
            {data.purchase_url && <div className="kv"><span>Buy</span><span><a href={data.purchase_url} target="_blank" rel="noreferrer">Find at Bookshop.org</a></span></div>}
          </section>
          <section className="card">
            <h3>Your reading</h3>
            {data.shelf_status ? (
              <div className="stack-sm">
                <div className="row"><span className="badge badge-curated"><Check size={12} /> On your bookshelf</span>{data.is_favourite && <span className="badge badge-clay"><Heart size={12} /> Favourite</span>}</div>
                <div className="kv"><span>Status</span><span>{data.shelf_status.replace(/_/g, ' ')}</span></div>
                <div className="kv"><span>Progress</span><span>{Math.round(data.progress_percent || 0)}%</span></div>
                {canRead && <Link to={`/books/${data.id}/read`} className="btn btn-primary btn-block"><BookOpen size={16} /> {isStarted ? 'Continue reading' : 'Open reader'}</Link>}
              </div>
            ) : (
              <p className="muted">This book is not on your bookshelf yet. Add it to “Want to read”, “Currently reading” or “Finished”, or mark it as a favourite.</p>
            )}
            <hr className="divider" />
            <h3 style={{ fontSize: '1rem' }}>Books similar to this one</h3>
            {data.similar?.length ? (
              <div className="mini-book-grid">
                {data.similar.slice(0, 4).map((b: any) => <BookCard key={b.id} book={b} />)}
              </div>
            ) : <p className="muted" style={{ margin: 0 }}>No similar books found in the catalog yet.</p>}
            {data.similar?.length > 4 && <Link to="/books" className="btn btn-ghost btn-sm" style={{ marginTop: '.5rem' }}>More in Books</Link>}
          </section>
        </div>
      )}

      {tab === 'preview' && (
        <section className="card">
          <div className="row-between">
            <h3 style={{ margin: 0 }}>{data.preview?.label || 'Book preview'}</h3>
            <span className={`badge ${data.preview?.kind === 'original_text' ? 'badge-ok' : 'badge-soft'}`}>
              {data.preview?.kind === 'original_text' ? 'Original text' : 'Catalog description'}
            </span>
          </div>
          {data.preview?.kind !== 'original_text' && (
            <p className="notice notice-olive" style={{ marginTop: '.6rem' }}>
              This is catalog information, not a sample of the book text. {canRead ? 'Open the reader to load the full text.' : 'The full text is not hosted. Use the borrow or buy links.'}
            </p>
          )}
          <div className="book-preview-text">{data.preview?.text || 'No preview is available.'}</div>
          {canRead && (
            <div className="row" style={{ marginTop: '.8rem' }}>
              <Link to={`/books/${data.id}/read`} className="btn btn-primary"><BookOpen size={16} /> {isStarted ? 'Continue reading' : 'Start reading'}</Link>
            </div>
          )}
        </section>
      )}

      {tab === 'reviews' && (
        <div className="grid grid-2" style={{ alignItems: 'start' }}>
          <section className="card">
            <h3>{data.my_review ? 'Edit your review' : 'Rate and review this book'}</h3>
            <form onSubmit={saveReview}>
              <div className="field">
                <label>Your rating</label>
                <StarPicker value={reviewRating} onChange={setReviewRating} />
              </div>
              <div className="field">
                <label htmlFor="rv-title">Review title (optional)</label>
                <input id="rv-title" className="input" value={reviewTitle} onChange={(e) => setReviewTitle(e.target.value)} maxLength={200} placeholder="Sum up your thoughts in a few words" />
              </div>
              <div className="field">
                <label htmlFor="rv-body">Your review</label>
                <textarea id="rv-body" className="input" value={reviewBody} onChange={(e) => setReviewBody(e.target.value)} maxLength={8000} placeholder="What did you think? What worked, and for whom?" />
              </div>
              <label className="check" style={{ marginBottom: '.8rem' }}>
                <input type="checkbox" checked={reviewSpoilers} onChange={(e) => setReviewSpoilers(e.target.checked)} /> This review contains spoilers
              </label>
              <div className="row">
                <button className="btn btn-primary" disabled={busy === 'review'}>{busy === 'review' ? 'Saving…' : data.my_review ? 'Update review' : 'Post review'}</button>
                {data.my_review && <button type="button" className="btn btn-danger btn-sm" onClick={deleteReview} disabled={busy === 'review'}><Trash2 size={14} /> Delete</button>}
              </div>
            </form>
            <p className="muted" style={{ fontSize: '.82rem', marginTop: '.7rem' }}>Your rating is visible to other readers with your review. Reviews are public on this book page.</p>
          </section>
          <section className="card">
            <div className="row-between">
              <h3 style={{ margin: 0 }}>Reader reviews</h3>
              <strong>{data.review_summary?.average ? `${data.review_summary.average.toFixed(1)} / 5` : 'No ratings yet'}</strong>
            </div>
            {data.review_summary?.count > 0 && (
              <div className="review-bars">
                {[5, 4, 3, 2, 1].map((n) => {
                  const c = data.review_summary.distribution?.[String(n)] || 0
                  const pct = data.review_summary.count ? Math.round(100 * c / data.review_summary.count) : 0
                  return <div key={n} className="mini-bar"><span>{n}★</span><div className="progress-bar"><div className="progress-fill tone-gold" style={{ width: `${pct}%` }} /></div><small>{c}</small></div>
                })}
              </div>
            )}
            {data.reviews?.length ? (
              <div className="stack-sm" style={{ marginTop: '.6rem' }}>
                {data.reviews.map((r: any) => {
                  const hidden = r.contains_spoilers && !showSpoilers[r.id]
                  return (
                    <div key={r.id} className="review-item">
                      <div className="row-between">
                        <div className="row" style={{ gap: '.35rem' }}>
                          <strong style={{ fontSize: '.92rem' }}>{r.user_name}{r.is_mine ? ' (you)' : ''}</strong>
                          <Stars value={r.rating} size={13} showValue={false} />
                        </div>
                        <small className="muted">{new Date(r.created_at).toLocaleDateString()}</small>
                      </div>
                      {r.title && <strong style={{ display: 'block', marginTop: '.2rem' }}>{r.title}</strong>}
                      {r.contains_spoilers && <span className="badge badge-warn" style={{ marginTop: '.25rem' }}>Contains spoilers</span>}
                      {hidden ? (
                        <button className="btn btn-ghost btn-sm" onClick={() => setShowSpoilers((s) => ({ ...s, [r.id]: true }))}>Show spoiler review</button>
                      ) : (
                        r.body && <p className="muted" style={{ margin: '.3rem 0 0', whiteSpace: 'pre-wrap' }}>{r.body}</p>
                      )}
                    </div>
                  )
                })}
              </div>
            ) : <p className="muted" style={{ marginTop: '.6rem' }}>No reviews yet. Be the first to rate this book.</p>}
          </section>
        </div>
      )}

      {tab === 'assistant' && (
        <section className="stack">
          <div className="card book-ai-panel">
            <div className="row-between">
              <div>
                <h3 style={{ marginBottom: '.15rem' }}><Sparkles size={18} style={{ verticalAlign: '-3px' }} /> AI Book Assistant</h3>
                <p className="muted" style={{ margin: 0, fontSize: '.88rem' }}>
                  {canRead ? 'Lumi answers from the actual book text when it is available, and always shows the passages used.' : 'The full text is not hosted. Lumi can only use catalog metadata for this book and will say so clearly.'}
                </p>
              </div>
              {chapters.length > 0 && (
                <select className="input" style={{ width: 'auto', maxWidth: 260 }} value={chapterId} onChange={(e) => setChapterId(e.target.value)} aria-label="Limit assistant to chapter">
                  <option value="">Whole book</option>
                  {chapters.map((c) => <option key={c.id} value={c.id}>{c.page_number ? `Page ${c.page_number}` : c.title}</option>)}
                </select>
              )}
            </div>
            {aiError && <div className="form-error" style={{ marginTop: '.7rem' }}>{aiError}</div>}

            <div className="ai-grid">
              {/* Ask */}
              <div className="ai-block">
                <h4><MessageCircleQuestion size={16} /> Ask about this book</h4>
                <form className="input-row" onSubmit={(e) => { e.preventDefault(); aiAsk(askQ, askMode) }}>
                  <input className="input" value={askQ} onChange={(e) => setAskQ(e.target.value)} placeholder="Ask about characters, ideas, events or themes…" aria-label="Ask about this book" />
                  <button className="btn btn-primary btn-sm" disabled={aiBusy === 'ask' || !askQ.trim()}>{aiBusy === 'ask' ? 'Thinking…' : 'Ask'}</button>
                </form>
                <div className="row" style={{ marginTop: '.4rem' }}>
                  {ASK_MODES.map((m) => <button key={m.id} className={`pill ${askMode === m.id ? 'active' : ''}`} type="button" onClick={() => setAskMode(m.id)}>{m.label}</button>)}
                </div>
                <div className="prompt-chips" style={{ marginTop: '.4rem' }}>
                  {['What is this book about?', 'Who are the main characters?', 'What are the key themes?'].map((p) => (
                    <button key={p} type="button" className="pill" onClick={() => { setAskQ(p); aiAsk(p, askMode) }}>{p}</button>
                  ))}
                </div>
                {askResult && (
                  <div className="ai-result">
                    <div className="row"><ReaderModeBadge mode={askResult.mode} /><span className="badge badge-soft">{askResult.kind === 'answer' ? 'Answer' : askResult.kind}</span></div>
                    {askResult.disclaimer && <p className="ai-disclaimer">{askResult.disclaimer}</p>}
                    {askResult.notice && <p className="muted" style={{ fontSize: '.82rem', margin: '.3rem 0' }}>{askResult.notice}</p>}
                    <div className="ai-answer">{askResult.answer}</div>
                    <AiCitations citations={askResult.citations} />
                  </div>
                )}
              </div>

              {/* Summarise */}
              <div className="ai-block">
                <h4><BookOpen size={16} /> Summarise {chapterId ? 'this chapter' : 'this book'}</h4>
                <button className="btn btn-primary btn-sm" onClick={aiSummarize} disabled={aiBusy === 'summary'}>{aiBusy === 'summary' ? 'Summarising…' : chapterId ? 'Summarise chapter' : 'Summarise book'}</button>
                {summary && (
                  <div className="ai-result">
                    <div className="row"><ReaderModeBadge mode={summary.mode} /><span className="badge badge-hybrid">Summary · not original text</span></div>
                    <p className="ai-disclaimer">{summary.disclaimer}</p>
                    {summary.notice && summary.mode !== 'ai' && <p className="muted" style={{ fontSize: '.82rem', margin: '.3rem 0' }}>{summary.notice}</p>}
                    <div className="ai-answer">{summary.summary}</div>
                    {summary.key_points?.length > 0 && <ul className="take-list">{summary.key_points.map((p: string, i: number) => <li key={i}>{p}</li>)}</ul>}
                    {summary.original_excerpt && (
                      <details className="ai-original">
                        <summary>Show original text excerpt (not the summary)</summary>
                        <blockquote className="source-quote">{summary.original_excerpt}</blockquote>
                      </details>
                    )}
                  </div>
                )}
              </div>

              {/* Explain */}
              <div className="ai-block">
                <h4><PenLine size={16} /> Explain a difficult passage</h4>
                <textarea className="input" style={{ minHeight: 86 }} value={passage} onChange={(e) => setPassage(e.target.value)}
                  placeholder="Paste a passage, or select text in the reader and send it here." />
                <button className="btn btn-primary btn-sm" style={{ marginTop: '.4rem' }} onClick={aiExplain} disabled={aiBusy === 'explain'}>{aiBusy === 'explain' ? 'Explaining…' : 'Explain this passage'}</button>
                {explanation && (
                  <div className="ai-result">
                    <div className="row"><ReaderModeBadge mode={explanation.mode} /></div>
                    {explanation.disclaimer && <p className="ai-disclaimer">{explanation.disclaimer}</p>}
                    {explanation.notice && explanation.mode !== 'ai' && <p className="muted" style={{ fontSize: '.82rem', margin: '.3rem 0' }}>{explanation.notice}</p>}
                    <div className="ai-answer">{explanation.explanation}</div>
                    {explanation.extra_notes?.length > 0 && <ul className="take-list">{explanation.extra_notes.map((n: string, i: number) => <li key={i}>{n}</li>)}</ul>}
                    <AiCitations citations={explanation.citations} />
                  </div>
                )}
              </div>

              {/* Discussion */}
              <div className="ai-block">
                <h4><MessageCircleQuestion size={16} /> Discussion questions</h4>
                <p className="muted" style={{ fontSize: '.84rem', margin: 0 }}>Start a book club or test your own understanding with open questions.</p>
                <button className="btn btn-primary btn-sm" style={{ marginTop: '.4rem' }} onClick={aiDiscussion} disabled={aiBusy === 'discussion'}>{aiBusy === 'discussion' ? 'Writing questions…' : 'Generate discussion questions'}</button>
                {discussion && (
                  <div className="ai-result">
                    <div className="row"><ReaderModeBadge mode={discussion.mode} /></div>
                    <p className="ai-disclaimer">{discussion.disclaimer}</p>
                    <ol className="discussion-list">
                      {discussion.questions?.map((q: any, i: number) => (
                        <li key={i}>
                          <strong>{q.question}</strong>
                          {q.context && <blockquote className="source-quote">{q.context}</blockquote>}
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </div>

              {/* Study */}
              <div className="ai-block ai-block-wide">
                <h4><Bookmark size={16} /> Turn this book into study tools</h4>
                <p className="muted" style={{ fontSize: '.84rem', margin: 0 }}>
                  Create flashcards or a quiz from {chapterId ? 'the selected chapter' : 'the book'}{passage.trim() ? ' plus your passage above' : ''}.
                  {canRead ? '' : ' These need the full text, which is not hosted for this title.'}
                </p>
                <div className="row" style={{ marginTop: '.45rem' }}>
                  <label className="muted" htmlFor="study-count" style={{ fontWeight: 700, fontSize: '.84rem' }}>How many?</label>
                  <input id="study-count" className="input" style={{ width: 80 }} type="number" min={1} max={20} value={studyCount} onChange={(e) => setStudyCount(Math.max(1, Math.min(20, Number(e.target.value) || 6)))} />
                  <button className="btn btn-olive btn-sm" onClick={() => aiStudy('flashcards')} disabled={!canRead || aiBusy === 'flashcards'}>{aiBusy === 'flashcards' ? 'Creating…' : 'Create flashcards'}</button>
                  <button className="btn btn-olive btn-sm" onClick={() => aiStudy('quiz')} disabled={!canRead || aiBusy === 'quiz'}>{aiBusy === 'quiz' ? 'Creating…' : 'Create quiz'}</button>
                </div>
                {studyResult && (
                  <div className="ai-result">
                    <div className="row">
                      <ReaderModeBadge mode={studyResult.data.mode} />
                      <span className="badge badge-ok">{studyResult.kind === 'flashcards' ? `${studyResult.data.card_count} cards` : `${studyResult.data.question_count} questions`}</span>
                    </div>
                    <p style={{ margin: '.4rem 0' }}><strong>{studyResult.data.title}</strong></p>
                    {studyResult.data.description && <p className="muted" style={{ fontSize: '.82rem' }}>{studyResult.data.description}</p>}
                    <button className="btn btn-primary btn-sm" onClick={() => nav(studyResult.kind === 'flashcards' ? `/flashcards?deck=${studyResult.data.id}` : `/quiz/${studyResult.data.id}`)}>
                      {studyResult.kind === 'flashcards' ? 'Open flashcard deck' : 'Start quiz'}
                    </button>
                  </div>
                )}
                {!canRead && <p className="notice notice-olive" style={{ marginTop: '.5rem' }}>Flashcards and quizzes are built from the book text. This book is metadata-only, so these tools are disabled. Use the borrowing or buying links instead.</p>}
              </div>
            </div>
          </div>
        </section>
      )}

      <Modal open={collOpen} onClose={() => setCollOpen(false)} title="Add to a collection">
        <div className="stack-sm">
          <p className="muted" style={{ margin: 0 }}>Collections are private. They are a custom way to group books on your bookshelf.</p>
          {collections.length === 0 && <p className="muted" style={{ margin: 0 }}>You have no collections yet. Create one below.</p>}
          {collections.map((c) => {
            const has = (data.collection_ids || []).includes(c.id)
            return (
              <label key={c.id} className="check" style={{ justifyContent: 'space-between', padding: '.45rem .6rem', borderRadius: 12, background: has ? '#F3F5EE' : 'var(--bg)' }}>
                <span><input type="checkbox" checked={has} onChange={() => toggleCollection(c)} /> {c.name}</span>
                <small className="muted">{c.book_count} book{c.book_count === 1 ? '' : 's'}</small>
              </label>
            )
          })}
          <hr className="divider" />
          <div className="input-row">
            <input className="input" value={newColl} onChange={(e) => setNewColl(e.target.value)} placeholder="New collection name" aria-label="New collection name" maxLength={100} />
            <button className="btn btn-primary btn-sm" onClick={createCollection} disabled={!newColl.trim()}><FolderPlus size={15} /> Create</button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
