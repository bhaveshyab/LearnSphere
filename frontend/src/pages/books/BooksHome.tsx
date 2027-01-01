import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, BookMarked, Compass, Lock, Search, Settings, Sparkles, Wand2 } from 'lucide-react'
import { api, errMsg } from '../../api'
import { ErrorNote, Loading, ModeBadge, useToast } from '../../ui'
import { AgeGateModal, BookCard, BookGrid, BookCover, ReaderModeBadge, ShelfRow } from './shared'

export default function BooksHome() {
  const nav = useNavigate()
  const { toast } = useToast()
  const [data, setData] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [q, setQ] = useState('')
  const [gateOpen, setGateOpen] = useState(false)
  const [isAdmin, setIsAdmin] = useState(false)
  const [pref, setPref] = useState('')
  const [includeAdult, setIncludeAdult] = useState(false)
  const [recBusy, setRecBusy] = useState(false)
  const [recResult, setRecResult] = useState<any | null>(null)

  const load = useCallback(() => {
    setError('')
    api('/api/books/discover').then((d) => {
      setData(d)
      if (!d.reader?.adult_allowed) setIncludeAdult(false)
    }).catch((e) => setError(errMsg(e)))
  }, [])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    api('/api/books/admin/status').then((s) => setIsAdmin(!!s.is_admin)).catch(() => undefined)
  }, [])

  const search = (e: React.FormEvent) => {
    e.preventDefault()
    nav(`/books/browse${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''}`)
  }

  const fav = async (book: any) => {
    try {
      await api(`/api/books/${book.id}/shelf`, { method: 'PUT', body: { is_favourite: !book.is_favourite } })
      toast(book.is_favourite ? 'Removed from favourites.' : 'Added to favourites.')
      setData((prev: any) => {
        if (!prev) return prev
        const upd = (list: any[]) => list.map((b) => b.id === book.id ? { ...b, is_favourite: !book.is_favourite, shelf_status: b.shelf_status || 'want_to_read' } : b)
        return {
          ...prev,
          recommended: upd(prev.recommended), continue_reading: upd(prev.continue_reading), similar: upd(prev.similar),
          shelves: prev.shelves.map((s: any) => ({ ...s, books: upd(s.books) })),
        }
      })
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const askRecs = async (e: React.FormEvent) => {
    e.preventDefault()
    setRecBusy(true)
    try {
      const res = await api('/api/books/recommend', { method: 'POST', body: { preference: pref, include_adult: includeAdult && !!data?.reader?.adult_allowed } })
      setRecResult(res)
    } catch (err) { toast(errMsg(err), 'error') } finally { setRecBusy(false) }
  }

  if (error && !data) return <div className="stack"><ErrorNote message={error} onRetry={load} /></div>
  if (!data) return <Loading label="Opening the bookstore…" />

  const adultAllowed = !!data.reader?.adult_allowed
  const categories: any[] = data.categories || []
  const shelves: any[] = data.shelves || []

  return (
    <div className="bookstore">
      <section className="book-hero">
        <div className="book-hero-text">
          <div className="rec-eyebrow" style={{ color: '#F3D9B5' }}>Books &amp; Reading</div>
          <h1>Your warm corner of the internet for books.</h1>
          <p>Discover real books from Project Gutenberg and Open Library, keep a private reading journal, and read EPUB and PDF books right inside LearnSphere.</p>
          <form className="book-hero-search" onSubmit={search}>
            <Search size={18} />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by title, author or topic…" aria-label="Search books" />
            <button className="btn btn-accent btn-sm" type="submit">Search</button>
          </form>
          <div className="row" style={{ marginTop: '.9rem' }}>
            <Link to="/books/browse" className="btn btn-outline btn-sm" style={{ background: 'rgba(255,253,248,.14)', color: '#FFFDF8', borderColor: 'rgba(255,253,248,.35)' }}><Compass size={15} /> Browse all books</Link>
            <Link to="/books/shelf" className="btn btn-outline btn-sm" style={{ background: 'rgba(255,253,248,.14)', color: '#FFFDF8', borderColor: 'rgba(255,253,248,.35)' }}><BookMarked size={15} /> My bookshelf</Link>
            {isAdmin && <Link to="/books/admin" className="btn btn-outline btn-sm" style={{ background: 'rgba(255,253,248,.14)', color: '#FFFDF8', borderColor: 'rgba(255,253,248,.35)' }}><Settings size={15} /> Manage catalog</Link>}
          </div>
        </div>
        <div className="book-hero-stack" aria-hidden="true">
          {data.recommended.slice(0, 3).map((b: any, i: number) => (
            <div key={b.id} className={`hero-book hero-book-${i}`}><BookCover book={b} size="lg" /></div>
          ))}
        </div>
      </section>

      <section className="book-section">
        <div className="section-title" style={{ marginTop: '.4rem' }}>
          <h2>Browse categories</h2>
          <small className="muted">19 collections, from self-help to science fiction</small>
        </div>
        <div className="category-grid">
          {categories.map((c) => c.adult && !adultAllowed ? (
            <button key={c.slug} className="category-card category-locked" onClick={() => setGateOpen(true)} title="Adult category · 18+">
              <span className="category-emoji" style={{ background: c.accent }}>{c.emoji}</span>
              <span style={{ minWidth: 0, textAlign: 'left' }}>
                <strong>{c.name}</strong>
                <small><Lock size={11} /> 18+ · Verify age to view</small>
              </span>
            </button>
          ) : (
            <Link key={c.slug} to={`/books/category/${c.slug}`} className={`category-card ${c.adult ? 'category-adult' : ''}`}>
              <span className="category-emoji" style={{ background: c.accent }}>{c.emoji}</span>
              <span style={{ minWidth: 0 }}>
                <strong>{c.name}</strong>
                <small>{c.book_count} book{c.book_count === 1 ? '' : 's'}{c.adult ? ' · 18+' : ''}</small>
              </span>
            </Link>
          ))}
        </div>
      </section>

      {data.self_help_shelves?.length > 0 && (
        <section className="book-section selfhelp-section">
          <div className="section-title" style={{ marginTop: '.4rem' }}>
            <h2>🌱 Self-help shelves</h2>
            <small className="muted">
              {data.self_help_summary?.total ?? 0} real Self-help book{(data.self_help_summary?.total ?? 0) === 1 ? '' : 's'} ·{' '}
              {data.self_help_summary?.full_text ?? 0} with full text in LearnSphere ·{' '}
              {data.self_help_summary?.metadata_only ?? 0} metadata-only with borrow/buy links
            </small>
          </div>
          <div className="subcat-chips" aria-label="Self-help subcategories">
            {(data.self_help_subcategories || []).map((sc: any) => (
              <Link key={sc.slug} to={`/books/category/self-help-and-personal-development?sub=${sc.slug}`}
                className="chip" title={sc.description}>
                {sc.emoji} {sc.name} <small>{sc.book_count}</small>
              </Link>
            ))}
          </div>
          {data.self_help_shelves.map((s: any) => (
            <ShelfRow key={s.key} title={s.title} books={s.books} subtitle={s.subtitle} />
          ))}
          <div className="row" style={{ marginTop: '.4rem' }}>
            <Link to="/books/category/self-help-and-personal-development" className="btn btn-outline btn-sm">
              Open all Self-help books <ArrowRight size={14} />
            </Link>
            <Link to="/books/browse?category=self-help-and-personal-development" className="btn btn-ghost btn-sm">
              Search live catalogues (Open Library, Gutenberg, Google Books, Internet Archive)
            </Link>
          </div>
        </section>
      )}

      {data.continue_reading.length > 0 && (
        <ShelfRow title="Continue reading" books={data.continue_reading} subtitle="Pick up where you left off" />
      )}

      <section className="book-shelf-section">
        <div className="section-title">
          <h2><Sparkles size={19} style={{ verticalAlign: '-3px' }} /> Recommended for you</h2>
          <small className="muted">{data.recommended_basis}</small>
        </div>
        <div className="card book-ai-rec">
          <form onSubmit={askRecs} className="book-ai-rec-form">
            <label htmlFor="book-pref" style={{ fontWeight: 800, fontSize: '.92rem' }}>Ask for a recommendation</label>
            <div className="input-row">
              <input id="book-pref" className="input" value={pref} onChange={(e) => setPref(e.target.value)}
                placeholder="e.g. a short classic mystery, or a gentle romance with humour" />
              <button className="btn btn-primary" disabled={recBusy}><Wand2 size={16} /> {recBusy ? 'Thinking…' : 'Recommend'}</button>
            </div>
            {adultAllowed && (
              <label className="check" style={{ marginTop: '.45rem' }}>
                <input type="checkbox" checked={includeAdult} onChange={(e) => setIncludeAdult(e.target.checked)} />
                Recommend from 18+ books only (kept separate from general picks)
              </label>
            )}
          </form>
          {recResult && (
            <div className="book-ai-rec-result">
              <div className="row" style={{ marginBottom: '.5rem' }}>
                <ReaderModeBadge mode={recResult.mode} />
                {recResult.include_adult && <span className="badge badge-clay">18+ picks</span>}
                <small className="muted">{recResult.notice || recResult.disclaimer}</small>
              </div>
              <BookGrid books={recResult.recommendations} />
            </div>
          )}
        </div>
        <div className="shelf-row">
          {data.recommended.map((b: any) => <BookCard key={b.id} book={b} onFavourite={fav} />)}
        </div>
      </section>

      {shelves.map((s) => <ShelfRow key={s.key} title={s.title} books={s.books} />)}

      <ShelfRow title="Books similar to your favourites" books={data.similar}
        subtitle={data.similar_basis?.length ? `More like ${data.similar_basis.slice(0, 3).join(', ')}` : undefined}
        empty="Favourite or finish a book and similar titles will appear here." />

      <section className="book-shelf-section">
        <div className="book-adult-box">
          <div>
            <h3 style={{ marginBottom: '.2rem' }}>{adultAllowed ? '18+ Mature collection' : 'Adult content (18+)'}</h3>
            {adultAllowed ? (
              <p className="muted" style={{ margin: 0 }}>These books are kept separate from general recommendations. You can hide them again from your Bookshelf.</p>
            ) : (
              <p className="muted" style={{ margin: 0 }}>
                Smut &amp; Erotica (18+) and Dark Romance are hidden. Verify that you are 18 or older to see them.
                No adult book, cover or recommendation is shown before the age gate.
              </p>
            )}
          </div>
          {adultAllowed ? (
            <Link to="/books/category/smut-and-erotica-18" className="btn btn-clay btn-sm">Open 18+ collection</Link>
          ) : (
            <button className="btn btn-clay btn-sm" onClick={() => setGateOpen(true)}><Lock size={14} /> I am 18+ · Show adult books</button>
          )}
        </div>
        {adultAllowed && (
          <>
            {data.adult_shelves.map((s: any) => <ShelfRow key={s.key} title={s.title} books={s.books} />)}
            {data.adult_recommended.length > 0 && (
              <ShelfRow title="Recommended for you in 18+" books={data.adult_recommended} subtitle="Adult picks stay separate from your general recommendations" />
            )}
          </>
        )}
      </section>

      <p className="muted" style={{ fontSize: '.82rem', marginTop: '1.4rem' }}>
        Catalog sources: <a href="https://www.gutenberg.org/" target="_blank" rel="noreferrer">Project Gutenberg</a> (public-domain EPUB full text),{' '}
        <a href="https://openlibrary.org/" target="_blank" rel="noreferrer">Open Library</a> (metadata and borrowing links),{' '}
        <a href="https://www.googleapis.com/books/v1/volumes" target="_blank" rel="noreferrer">Google Books</a> and{' '}
        <a href="https://archive.org/" target="_blank" rel="noreferrer">Internet Archive</a> (live discovery).
        LearnSphere does not host copyrighted books without permission. <Link to="/books/browse">Search Open Library <ArrowRight size={12} style={{ verticalAlign: '-1px' }} /></Link>
      </p>

      <AgeGateModal open={gateOpen} onClose={() => setGateOpen(false)} onVerified={load} />
    </div>
  )
}
