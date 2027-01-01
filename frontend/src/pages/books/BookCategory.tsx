import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, BookOpen, Lock } from 'lucide-react'
import { api, errMsg } from '../../api'
import { EmptyState, ErrorNote, Loading, useToast } from '../../ui'
import { AgeGateModal, AvailabilityBadge, BookCover, ShelfStatusSelect, Stars, tintFor } from './shared'

const SELF_HELP_SLUG = 'self-help-and-personal-development'

const SORTS = [
  { id: 'rating', label: 'Highest rated' },
  { id: 'popular', label: 'Most popular' },
  { id: 'newest', label: 'Recently added' },
  { id: 'title', label: 'Title A–Z' },
  { id: 'year', label: 'Publication year' },
]

export default function BookCategory() {
  const { slug = '' } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [params, setParams] = useSearchParams()
  const sub = params.get('sub') || ''
  const page = Math.max(1, Number(params.get('page') || 1))
  const [data, setData] = useState<any | null>(null)
  const [cat, setCat] = useState<any | null>(null)
  const [sort, setSort] = useState('rating')
  const [error, setError] = useState('')
  const [gateOpen, setGateOpen] = useState(false)
  const [meta, setMeta] = useState<any | null>(null)
  const [subcats, setSubcats] = useState<any[]>([])
  const isSelfHelp = slug === SELF_HELP_SLUG

  const loadCat = useCallback(() => {
    api('/api/books/categories').then((d) => {
      const c = (d.categories || []).find((x: any) => x.slug === slug)
      setMeta(c || null)
      setSubcats(d.self_help_subcategories || [])
    }).catch(() => undefined)
  }, [slug])

  useEffect(() => { loadCat() }, [loadCat])

  const setSub = (nextSub: string) => {
    const next = new URLSearchParams(params)
    if (nextSub) next.set('sub', nextSub); else next.delete('sub')
    next.delete('page')
    setParams(next, { replace: true })
  }
  const setPage = (p: number) => {
    const next = new URLSearchParams(params)
    if (p > 1) next.set('page', String(p)); else next.delete('page')
    setParams(next, { replace: true })
  }

  const load = useCallback(() => {
    setError('')
    const p = new URLSearchParams({ category: slug, sort, limit: '24', page: String(page) })
    if (sub) p.set('subcategory', sub)
    api(`/api/books?${p.toString()}`).then(setData).catch((e) => setError(errMsg(e)))
  }, [slug, sort, sub, page])

  useEffect(() => { load() }, [load])

  const fav = async (book: any) => {
    try {
      await api(`/api/books/${book.id}/shelf`, { method: 'PUT', body: { is_favourite: !book.is_favourite } })
      toast(book.is_favourite ? 'Removed from favourites.' : 'Added to favourites.')
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const setStatus = async (book: any, status: string) => {
    if (!status) return
    try {
      await api(`/api/books/${book.id}/shelf`, { method: 'PUT', body: { status } })
      toast('Bookshelf updated.')
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  if (error && !data) return <div className="stack"><ErrorNote message={error} onRetry={load} /></div>
  if (!data) return <Loading label="Opening the collection…" />

  const isAdult = !!meta?.adult
  const locked = isAdult && !data.adult_allowed
  const accent = meta?.accent || tintFor(slug)

  return (
    <div>
      <Link to="/books" className="btn btn-ghost btn-sm" style={{ marginBottom: '.5rem' }}><ArrowLeft size={15} /> Books &amp; Reading</Link>

      <section className="category-hero" style={{ background: `linear-gradient(135deg, ${accent}, #3E2B22)` }}>
        <div className="category-hero-icon">{meta?.emoji || '📚'}</div>
        <div style={{ minWidth: 0 }}>
          <div className="rec-eyebrow" style={{ color: '#F3D9B5' }}>{isAdult ? 'Adult category · 18+' : 'Book collection'}</div>
          <h1>{meta?.name || slug.replace(/-/g, ' ')}</h1>
          <p>{meta?.description || 'Books in this collection.'}</p>
          <div className="row">
            <span className="badge" style={{ background: 'rgba(255,253,248,.18)', color: '#FFFDF8' }}><BookOpen size={12} /> {meta?.book_count ?? data.total} book{(meta?.book_count ?? data.total) === 1 ? '' : 's'}</span>
            {isAdult && <span className="badge" style={{ background: 'rgba(185,104,88,.85)', color: '#fff' }}><Lock size={12} /> Mature content · age gate</span>}
          </div>
        </div>
      </section>

      {locked ? (
        <div className="card" style={{ marginTop: '1.2rem', textAlign: 'center', padding: '2rem 1rem' }}>
          <div className="empty-icon">🔞</div>
          <h3>This collection is for adults (18+)</h3>
          <p className="muted" style={{ maxWidth: 520, margin: '0 auto .9rem' }}>
            “{meta?.name}” contains mature themes and possibly explicit content. Confirm your age to view these books.
            They stay hidden from recommendations until you do.
          </p>
          <button className="btn btn-clay" onClick={() => setGateOpen(true)}><Lock size={15} /> I am 18+ · Verify age</button>
        </div>
      ) : data.books.length === 0 ? (
        <EmptyState icon={<BookOpen size={38} />} title="No books here yet"
          text="This collection is empty in the catalog. Search Open Library to add a real title."
          action={<Link to={`/books/browse?category=${slug}`} className="btn btn-primary">Search Open Library</Link>} />
      ) : (
        <>
          {isSelfHelp && subcats.length > 0 && (
            <div className="subcat-chips" role="tablist" aria-label="Self-help subcategories">
              <button role="tab" aria-selected={!sub} className={`chip ${!sub ? 'chip-active' : ''}`} onClick={() => setSub('')}>
                All Self-help <small>{meta?.book_count ?? data.total}</small>
              </button>
              {subcats.map((sc) => (
                <button key={sc.slug} role="tab" aria-selected={sub === sc.slug}
                  className={`chip ${sub === sc.slug ? 'chip-active' : ''}`} onClick={() => setSub(sc.slug)}
                  title={sc.description}>
                  {sc.emoji} {sc.name} <small>{sc.book_count}</small>
                </button>
              ))}
            </div>
          )}
          <div className="row-between" style={{ margin: '1.1rem 0 .7rem' }}>
            <h2 style={{ margin: 0 }}>{sub ? (subcats.find((x) => x.slug === sub)?.name || 'Self-help') : `Books in ${meta?.name || 'this category'}`}</h2>
            <select className="input" style={{ width: 'auto' }} value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort collection">
              {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>) }
              </select>
          </div>
          <div className="book-grid">
            {data.books.map((b: any) => (
              <div key={b.id} className="book-card-wrap">
                <div className="book-card">
                  <Link to={`/books/${b.id}`} className="book-cover-link" aria-label={`Open ${b.title}`}><BookCover book={b} size="md" /></Link>
                  <div className="book-card-body">
                    <Link to={`/books/${b.id}`} className="book-card-title clamp-2">{b.title}</Link>
                    <div className="book-author clamp-1">{b.author}</div>
                    <div className="book-card-rating"><Stars value={b.rating ?? b.external_rating} count={b.rating ? b.rating_count : b.external_rating_count} /></div>
                    <div className="book-card-foot"><span>{b.publication_year || 'Year unknown'}</span><span>·</span><span>{b.can_read_in_app ? 'Read in app' : b.subcategory ? (subcats.find((x) => x.slug === b.subcategory)?.name || 'Self-help') : 'Self-help'}</span></div>
                    <div style={{ marginTop: '.3rem' }}><AvailabilityBadge item={b} /></div>
                    {b.content_warnings?.length > 0 && <div className="book-warning-line clamp-2">⚠ {b.content_warnings.slice(0, 3).join(' · ')}</div>}
                  </div>
                </div>
                <ShelfStatusSelect value={b.shelf_status} onChange={(v) => setStatus(b, v)} />
              </div>
            ))}
          </div>
          {data.pages > 1 && (
            <div className="pagination-row">
              <button className="btn btn-outline btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
              <small className="muted">Page {data.page} of {data.pages} · {data.total} book{data.total === 1 ? '' : 's'}</small>
              <button className="btn btn-outline btn-sm" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>Next</button>
            </div>
          )}
          <p className="muted" style={{ fontSize: '.82rem', marginTop: '1.2rem' }}>
            Looking for more? <Link to={`/books/browse?category=${slug}${sub ? `&subcategory=${sub}` : ''}`}>Search live catalogues and filter this category</Link>.
            Results marked “Full text available” can be read in LearnSphere. Other titles show real borrow or bookstore links only.
          </p>
        </>
      )}

      <AgeGateModal open={gateOpen} onClose={() => setGateOpen(false)} onVerified={() => { loadCat(); load() }} />
    </div>
  )
}
