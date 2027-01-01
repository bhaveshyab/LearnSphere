import { useState } from 'react'
import { Link } from 'react-router-dom'
import { BookOpen, Bookmark, ExternalLink, Heart, Lock, Star } from 'lucide-react'
import { api, errMsg } from '../../api'
import { Modal, ProgressBar, useToast } from '../../ui'

export const COVER_TINTS = ['#6F4E37', '#78916C', '#B98250', '#B96858', '#A58F7A', '#D49B53', '#5C4A44', '#7C8FA6']

export function tintFor(seed: string): string {
  let h = 0
  for (let i = 0; i < (seed || '').length; i++) h = (h * 31 + seed.charCodeAt(i)) % 9973
  return COVER_TINTS[h % COVER_TINTS.length]
}

export function BookCover({ book, size = 'md' }: { book: any; size?: 'xs' | 'sm' | 'md' | 'lg' }) {
  const [failed, setFailed] = useState(false)
  const showImg = book.cover_url && !failed
  return (
    <div className={`book-cover book-cover-${size}`} style={{ background: `linear-gradient(160deg, ${tintFor(book.title || '')}, #3E2B22)` }}>
      {showImg ? (
        <img src={book.cover_url} alt={`Cover of ${book.title}`} loading="lazy" onError={() => setFailed(true)} />
      ) : (
        <div className="book-cover-fallback" aria-hidden="true">
          <span className="book-spine" />
          <strong>{book.title}</strong>
          <small>{book.author}</small>
        </div>
      )}
      {book.is_adult && <span className="book-adult-flag">18+</span>}
      {book.progress_percent > 0 && book.progress_percent < 100 && (
        <span className="book-progress-flag"><ProgressBar percent={book.progress_percent} /></span>
      )}
    </div>
  )
}

export function Stars({ value, count, size = 14, showValue = true }: { value?: number | null; count?: number | null; size?: number; showValue?: boolean }) {
  if (value === null || value === undefined) return <span className="muted book-no-rating">No ratings yet</span>
  const full = Math.round(value)
  return (
    <span className="stars" title={`${value} out of 5`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <Star key={i} size={size} fill={i <= full ? '#D49B53' : 'none'} color="#D49B53" strokeWidth={1.8} />
      ))}
      {showValue && <span className="stars-value">{Number(value).toFixed(1)}</span>}
      {count !== undefined && count !== null && count > 0 && <span className="muted stars-count">({count})</span>}
    </span>
  )
}

export function BookBadges({ book }: { book: any }) {
  return (
    <div className="row" style={{ gap: '.3rem' }}>
      {book.is_adult && <span className="badge badge-clay">18+ Mature</span>}
      {book.is_staff_pick && <span className="badge badge-curated">Staff pick</span>}
      {book.is_bestseller && <span className="badge badge-hybrid">Bestseller</span>}
      {book.is_hidden_gem && <span className="badge badge-soft">Hidden gem</span>}
    </div>
  )
}

/** Honest availability label. Never says a copyrighted book is free to read. */
export function AvailabilityBadge({ item, full }: { item: any; full?: boolean }) {
  const avail = item.availability || (item.can_read_in_app
    ? { type: 'full_text', label: 'Full text available · read in app', short: 'Read in app' }
    : { type: 'metadata_only', label: 'Metadata only · external link', short: 'Metadata only' })
  const map: Record<string, { cls: string; icon: any }> = {
    full_text: { cls: 'badge-ok', icon: <BookOpen size={12} /> },
    public_domain_epub: { cls: 'badge-curated', icon: <BookOpen size={12} /> },
    borrow: { cls: 'badge-hybrid', icon: <Bookmark size={12} /> },
    metadata_only: { cls: 'badge-soft', icon: <ExternalLink size={12} /> },
  }
  const m = map[avail.type] || map.metadata_only
  return (
    <span className={`badge ${m.cls} book-avail-badge`} title={avail.label}>
      {m.icon} {full ? avail.label : (avail.short || avail.label)}
    </span>
  )
}

export function BookCard({ book, onFavourite }: { book: any; onFavourite?: (b: any) => void }) {
  const rating = book.rating ?? book.external_rating
  const ratingCount = book.rating ? book.rating_count : book.external_rating_count
  return (
    <div className="book-card">
      <Link to={`/books/${book.id}`} className="book-cover-link" aria-label={`Open ${book.title}`}>
        <BookCover book={book} size="md" />
      </Link>
      <div className="book-card-body">
        <div className="book-card-top">
          <Link to={`/books/${book.id}`} className="book-card-title clamp-2">{book.title}</Link>
          {onFavourite && (
            <button
              className={`icon-btn book-fav-btn ${book.is_favourite ? 'active' : ''}`}
              title={book.is_favourite ? 'Remove from favourites' : 'Add to favourites'}
              aria-label={book.is_favourite ? 'Remove from favourites' : 'Add to favourites'}
              onClick={() => onFavourite(book)}
            >
              <Heart size={16} fill={book.is_favourite ? '#B96858' : 'none'} color="#B96858" />
            </button>
          )}
        </div>
        <div className="book-author clamp-1">{book.author}</div>
        <div className="book-card-rating">
          <Stars value={rating} count={ratingCount} />
          <span className="book-rating-src">{book.rating ? 'reader reviews' : (book.external_rating ? 'Open Library' : '')}</span>
        </div>
        <div className="book-card-foot">
          <span>{book.publication_year || 'Year unknown'}</span>
          <span>·</span>
          <span>{book.category_name}</span>
        </div>
        <div style={{ marginTop: '.3rem' }}><AvailabilityBadge item={book} /></div>
        {book.shelf_status && (
          <span className="book-shelf-tag">
            {book.shelf_status === 'reading' ? `Reading · ${Math.round(book.progress_percent || 0)}%` :
              book.shelf_status === 'finished' ? 'Finished' :
                book.shelf_status === 'want_to_read' ? 'Want to read' : 'Abandoned'}
          </span>
        )}
      </div>
    </div>
  )
}

export function ShelfRow({ title, books, subtitle, empty }: { title: string; books: any[]; subtitle?: string; empty?: string }) {
  if (!books || books.length === 0) {
    return empty ? (
      <section className="book-shelf-section">
        <div className="section-title"><h2>{title}</h2></div>
        <div className="card"><p className="muted" style={{ margin: 0 }}>{empty}</p></div>
      </section>
    ) : null
  }
  return (
    <section className="book-shelf-section">
      <div className="section-title">
        <h2>{title}</h2>
        {subtitle && <small className="muted">{subtitle}</small>}
      </div>
      <div className="shelf-row">
        {books.map((b) => <BookCard key={b.id} book={b} />)}
      </div>
    </section>
  )
}

export function BookGrid({ books, onFavourite }: { books: any[]; onFavourite?: (b: any) => void }) {
  return (
    <div className="book-grid">
      {books.map((b) => <BookCard key={b.id} book={b} onFavourite={onFavourite} />)}
    </div>
  )
}

export function AccessBadge({ book }: { book: any }) {
  return <AvailabilityBadge item={book} full />
}

export function ReaderModeBadge({ mode }: { mode?: string | null }) {
  if (!mode) return null
  const map: Record<string, { label: string; cls: string }> = {
    ai: { label: 'AI-generated · Ollama', cls: 'badge-ai' },
    extractive: { label: 'Extractive · no LLM', cls: 'badge-extractive' },
    metadata_only: { label: 'Catalog metadata only', cls: 'badge-soft' },
  }
  const m = map[mode] || { label: mode, cls: 'badge-soft' }
  return <span className={`badge ${m.cls}`}>{m.label}</span>
}

export function BookRatingSource({ book }: { book: any }) {
  if (book.rating_count > 0) {
    return <small className="muted">Reader rating from {book.rating_count} review{book.rating_count === 1 ? '' : 's'} on LearnSphere</small>
  }
  if (book.external_rating) {
    return <small className="muted">Rating from Open Library readers ({book.external_rating_count || 0} ratings). No LearnSphere reviews yet.</small>
  }
  return <small className="muted">No ratings yet.</small>
}

export function ShelfStatusSelect({ value, onChange, busy }: { value: string | null; onChange: (v: string) => void; busy?: boolean }) {
  return (
    <select className="input book-shelf-select" value={value || ''} disabled={busy} onChange={(e) => onChange(e.target.value)} aria-label="Bookshelf status">
      <option value="" disabled>Add to bookshelf…</option>
      <option value="want_to_read">Want to read</option>
      <option value="reading">Currently reading</option>
      <option value="finished">Finished</option>
      <option value="abandoned">Abandoned</option>
    </select>
  )
}

export const SHELF_LABELS: Record<string, string> = {
  want_to_read: 'Want to read', reading: 'Currently reading', finished: 'Finished', abandoned: 'Abandoned',
}

/** 18+ age gate. Calls the server to verify the user's age, then unlocks adult content. */
export function AgeGateModal({ open, onClose, onVerified }: { open: boolean; onClose: () => void; onVerified?: () => void }) {
  const { toast } = useToast()
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async () => {
    if (!checked) return
    setBusy(true)
    setError('')
    try {
      await api('/api/books/reader/verify-age', { method: 'POST', body: { confirm: true } })
      toast('Age confirmed. Adult categories are now visible.')
      setChecked(false)
      onVerified?.()
      onClose()
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal open={open} onClose={onClose} title="Adult content (18+)">
      <div className="stack-sm">
        <div className="notice notice-clay">
          <strong><Lock size={14} style={{ verticalAlign: '-2px' }} /> Adults only.</strong> The Smut &amp; Erotica (18+) and Dark Romance
          categories contain sexually explicit material, violence and other mature themes. They are hidden by default.
        </div>
        <p className="muted" style={{ margin: 0 }}>
          By continuing, you confirm that you are at least 18 years old and that it is legal for you to view adult content where you live.
          You can hide adult content again at any time from your Bookshelf.
        </p>
        <label className="check">
          <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
          I am 18 or older and I want to see adult categories.
        </label>
        {error && <div className="form-error">{error}</div>}
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-clay" disabled={!checked || busy} onClick={submit}>{busy ? 'Confirming…' : 'Confirm and show 18+ books'}</button>
        </div>
      </div>
    </Modal>
  )
}
