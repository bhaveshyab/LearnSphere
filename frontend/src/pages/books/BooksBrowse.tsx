import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { BookOpen, Filter, Globe, Plus, Search, X } from 'lucide-react'
import { api, errMsg } from '../../api'
import { EmptyState, ErrorNote, Loading, Modal, useToast } from '../../ui'
import { AvailabilityBadge, BookCard, BookCover, ShelfStatusSelect } from './shared'

const SORTS = [
  { id: 'relevance', label: 'Best match' },
  { id: 'popular', label: 'Most popular' },
  { id: 'rating', label: 'Highest rated' },
  { id: 'newest', label: 'Recently added' },
  { id: 'title', label: 'Title A–Z' },
  { id: 'year', label: 'Publication year' },
]

export default function BooksBrowse() {
  const [params, setParams] = useSearchParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const q = params.get('q') || ''
  const category = params.get('category') || 'all'
  const subcategory = params.get('subcategory') || ''
  const author = params.get('author') || ''
  const yearMin = params.get('year_min') || ''
  const yearMax = params.get('year_max') || ''
  const minRating = params.get('min_rating') || ''
  const sort = params.get('sort') || 'relevance'
  const page = Math.max(1, Number(params.get('page') || 1))

  const [data, setData] = useState<any | null>(null)
  const [facets, setFacets] = useState<any>({ authors: [], year_min: null, year_max: null })
  const [cats, setCats] = useState<any[]>([])
  const [subcats, setSubcats] = useState<any[]>([])
  const [adultAllowed, setAdultAllowed] = useState(false)
  const [error, setError] = useState('')
  const [qInput, setQInput] = useState(q)
  const [showFilters, setShowFilters] = useState(false)

  const [liveOpen, setLiveOpen] = useState(false)
  const [liveQ, setLiveQ] = useState('')
  const [liveProvider, setLiveProvider] = useState('all')
  const [liveBusy, setLiveBusy] = useState(false)
  const [liveData, setLiveData] = useState<any | null>(null)
  const [liveError, setLiveError] = useState('')
  const [importTarget, setImportTarget] = useState<any | null>(null)
  const [importCat, setImportCat] = useState('self-help-and-personal-development')
  const [importSub, setImportSub] = useState('personal-development')
  const [importBusy, setImportBusy] = useState(false)

  const setParam = (patch: Record<string, string>) => {
    const next = new URLSearchParams(params)
    Object.entries(patch).forEach(([k, v]) => { if (v) next.set(k, v); else next.delete(k) })
    if (!('page' in patch)) next.delete('page')
    setParams(next, { replace: true })
  }

  useEffect(() => { setQInput(q) }, [q])

  const load = useCallback(() => {
    setError('')
    const p = new URLSearchParams()
    if (q) p.set('q', q)
    if (category !== 'all') p.set('category', category)
    if (subcategory) p.set('subcategory', subcategory)
    if (author) p.set('author', author)
    if (yearMin) p.set('year_min', yearMin)
    if (yearMax) p.set('year_max', yearMax)
    if (minRating) p.set('min_rating', minRating)
    p.set('sort', sort)
    p.set('page', String(page))
    p.set('limit', '24')
    api(`/api/books?${p.toString()}`).then((d) => { setData(d); setAdultAllowed(!!d.adult_allowed) }).catch((e) => setError(errMsg(e)))
  }, [q, category, subcategory, author, yearMin, yearMax, minRating, sort, page])

  useEffect(() => {
    const t = setTimeout(load, 200)
    return () => clearTimeout(t)
  }, [load])

  useEffect(() => {
    api('/api/books/categories').then((d) => { setCats(d.categories || []); setSubcats(d.self_help_subcategories || []) }).catch(() => undefined)
  }, [category])

  useEffect(() => {
    const p = new URLSearchParams()
    if (q) p.set('q', q)
    if (category !== 'all') p.set('category', category)
    api(`/api/books/search/facets?${p.toString()}`).then(setFacets).catch(() => undefined)
  }, [q, category, subcategory])

  const submitSearch = (e: React.FormEvent) => {
    e.preventDefault()
    setParam({ q: qInput.trim(), page: '' })
  }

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
      toast(`Moved to “${status.replace(/_/g, ' ')}”.`)
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const runLive = async (pageNo = 1, e?: React.FormEvent) => {
    e?.preventDefault()
    const term = (liveQ || q).trim()
    if (term.length < 2) { setLiveError('Type at least two characters.'); return }
    setLiveBusy(true); setLiveError('')
    try {
      const res = await api(`/api/books/discover/live?q=${encodeURIComponent(term)}&provider=${liveProvider}&page=${pageNo}&limit=8`)
      setLiveData(res)
    } catch (err) {
      setLiveError(errMsg(err)); setLiveData(null)
    } finally { setLiveBusy(false) }
  }

  const openLive = () => {
    setLiveOpen(true)
    if (!liveData && (q || liveQ)) setLiveQ(liveQ || q)
  }

  const startImport = (item: any) => {
    setImportTarget(item)
    if (category === 'self-help-and-personal-development') {
      setImportCat('self-help-and-personal-development')
      setImportSub(subcategory || 'personal-development')
    } else {
      setImportCat(importCats[0]?.slug || 'self-help-and-personal-development')
    }
  }

  const doImport = async () => {
    if (!importTarget) return
    setImportBusy(true)
    try {
      let book: any
      if (importTarget.provider === 'gutenberg') {
        const qs = new URLSearchParams({ category: importCat })
        if (importCat === 'self-help-and-personal-development' && importSub) qs.set('subcategory', importSub)
        book = await api(`/api/books/from-gutenberg/${importTarget.source_id}?${qs.toString()}`, { method: 'POST' })
        toast('Added from Project Gutenberg. Full text is available in the reader.')
      } else {
        book = await api('/api/books/from-openlibrary', { method: 'POST', body: { work_key: importTarget.work_key, category: importCat } })
        toast('Added to the LearnSphere catalog as a metadata-only title.')
      }
      setImportTarget(null)
      nav(`/books/${book.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setImportBusy(false) }
  }

  const activeFilters = [category !== 'all', !!subcategory, !!author, !!yearMin, !!yearMax, !!minRating, sort !== 'relevance'].filter(Boolean).length
  const importCats = cats.filter((c) => !c.adult || adultAllowed)
  const clearAll = () => setParams(q ? new URLSearchParams({ q }) : new URLSearchParams(), { replace: true })

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Browse books</h1>
          <p>Search the LearnSphere catalog by title, author, genre, publication year and rating.</p>
        </div>
        <div className="page-head-actions">
          <button className="btn btn-outline btn-sm" onClick={openLive}><Globe size={15} /> Search live sources</button>
          <Link to="/books/shelf" className="btn btn-outline btn-sm">My bookshelf</Link>
        </div>
      </div>

      <form className="search-row" onSubmit={submitSearch}>
        <div style={{ position: 'relative', flex: 1, minWidth: 220 }}>
          <Search size={17} style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: '#887565' }} />
          <input className="input" style={{ paddingLeft: '2.2rem', width: '100%' }} value={qInput} onChange={(e) => setQInput(e.target.value)}
            placeholder="Search books, authors or topics…" aria-label="Search books" />
        </div>
        <button className="btn btn-primary" type="submit">Search</button>
        <select className="input" style={{ width: 'auto' }} value={sort} onChange={(e) => setParam({ sort: e.target.value === 'relevance' ? '' : e.target.value })} aria-label="Sort books">
          {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
        <button type="button" className={`btn btn-sm ${activeFilters ? 'btn-accent' : 'btn-outline'}`} onClick={() => setShowFilters((v) => !v)}>
          <Filter size={15} /> Filters{activeFilters ? ` (${activeFilters})` : ''}
        </button>
      </form>

      {showFilters && (
        <div className="card book-filter-panel">
          <div className="book-filter-grid">
            <div className="field">
              <label htmlFor="f-cat">Genre</label>
              <select id="f-cat" className="input" value={category} onChange={(e) => setParam({ category: e.target.value === 'all' ? '' : e.target.value })}>
                <option value="all">All categories</option>
                {cats.filter((c) => !c.adult || adultAllowed).map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="f-sub">Self-help subcategory</label>
              <select id="f-sub" className="input" value={subcategory} onChange={(e) => setParam({ subcategory: e.target.value === 'all' ? '' : e.target.value })}>
                <option value="">All Self-help subcategories</option>
                {subcats.map((sc) => <option key={sc.slug} value={sc.slug}>{sc.emoji} {sc.name} ({sc.book_count})</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="f-author">Author</label>
              <select id="f-author" className="input" value={author} onChange={(e) => setParam({ author: e.target.value })}>
                <option value="">All authors</option>
                {(facets.authors || []).map((a: string) => <option key={a} value={a}>{a}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="f-ymin">Publication year from</label>
              <input id="f-ymin" className="input" type="number" min={1} max={2100} placeholder={facets.year_min ? `e.g. ${facets.year_min}` : 'e.g. 1900'}
                value={yearMin} onChange={(e) => setParam({ year_min: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="f-ymax">Publication year to</label>
              <input id="f-ymax" className="input" type="number" min={1} max={2100} placeholder={facets.year_max ? `e.g. ${facets.year_max}` : 'e.g. 2020'}
                value={yearMax} onChange={(e) => setParam({ year_max: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="f-rating">Minimum rating</label>
              <select id="f-rating" className="input" value={minRating} onChange={(e) => setParam({ min_rating: e.target.value })}>
                <option value="">Any rating</option>
                <option value="4.5">4.5+ stars</option>
                <option value="4">4+ stars</option>
                <option value="3.5">3.5+ stars</option>
                <option value="3">3+ stars</option>
              </select>
            </div>
          </div>
          <div className="row-between">
            <small className="muted">Rating uses LearnSphere reader reviews when available; otherwise the Open Library rating is shown and used for filtering.</small>
            <button className="btn btn-ghost btn-sm" onClick={clearAll}>Clear all filters</button>
          </div>
        </div>
      )}

      {(category === 'self-help-and-personal-development' || subcategory) && subcats.length > 0 && (
        <div className="subcat-chips" role="tablist" aria-label="Self-help subcategories">
          <button role="tab" aria-selected={!subcategory} className={`chip ${!subcategory ? 'chip-active' : ''}`} onClick={() => setParam({ subcategory: '' })}>All Self-help</button>
          {subcats.map((sc) => (
            <button key={sc.slug} role="tab" aria-selected={subcategory === sc.slug}
              className={`chip ${subcategory === sc.slug ? 'chip-active' : ''}`} onClick={() => setParam({ subcategory: sc.slug })} title={sc.description}>
              {sc.emoji} {sc.name} <small>{sc.book_count}</small>
            </button>
          ))}
        </div>
      )}

      {error && <ErrorNote message={error} onRetry={load} />}
      {!data ? <Loading label="Searching the shelves…" /> : (
        <>
          <div className="section-title">
            <h2>{q ? `Results for “${q}”` : category !== 'all' ? cats.find((c) => c.slug === category)?.name || 'Books' : 'All books'}</h2>
            <small className="muted">{data.total} book{data.total === 1 ? '' : 's'}</small>
          </div>
          {data.books.length === 0 ? (
            <EmptyState icon={<BookOpen size={38} />} title="No books match these filters"
              text="Try a different search, widen the year range, or search the live catalogues for more books."
              action={<div className="row" style={{ justifyContent: 'center' }}>
                <button className="btn btn-outline" onClick={clearAll}>Clear filters</button>
                <button className="btn btn-primary" onClick={openLive}><Globe size={15} /> Search live sources</button>
              </div>} />
          ) : (
            <>
              <div className="book-grid">
                {data.books.map((b: any) => (
                  <div key={b.id} className="book-card-wrap">
                    <BookCard book={b} onFavourite={fav} />
                    <ShelfStatusSelect value={b.shelf_status} onChange={(v) => setStatus(b, v)} />
                  </div>
                ))}
              </div>
              {data.pages > 1 && (
                <div className="pagination-row">
                  <button className="btn btn-outline btn-sm" disabled={page <= 1} onClick={() => setParam({ page: String(page - 1) })}>Previous</button>
                  <small className="muted">Page {data.page} of {data.pages}</small>
                  <button className="btn btn-outline btn-sm" disabled={page >= data.pages} onClick={() => setParam({ page: String(page + 1) })}>Next</button>
                </div>
              )}
            </>
          )}
        </>
      )}

      <Modal open={liveOpen} onClose={() => setLiveOpen(false)} title="Search live book catalogues" wide>
        <div className="stack-sm">
          <p className="muted" style={{ margin: 0 }}>
            Search real books from Open Library, Project Gutenberg, Google Books and Internet Archive. Results are cached for
            5 minutes and de-duplicated. Availability labels are honest: full text in app, public-domain EPUB/PDF, borrow via an
            authorised provider, or metadata only with an external link.
          </p>
          <form className="input-row" onSubmit={(e) => runLive(1, e)}>
            <input className="input" value={liveQ} onChange={(e) => setLiveQ(e.target.value)} placeholder="Title, author or topic, e.g. Atomic Habits" aria-label="Search live catalogues" />
            <select className="input" style={{ width: 'auto' }} value={liveProvider} onChange={(e) => setLiveProvider(e.target.value)} aria-label="Source">
              <option value="all">All sources</option>
              <option value="openlibrary">Open Library</option>
              <option value="gutenberg">Project Gutenberg</option>
              <option value="googlebooks">Google Books</option>
              <option value="internetarchive">Internet Archive</option>
            </select>
            <button className="btn btn-primary" disabled={liveBusy}>{liveBusy ? 'Searching…' : 'Search'}</button>
          </form>
          {liveError && <ErrorNote message={liveError} />}
          {liveBusy && <Loading label="Asking the book catalogues…" />}
          {liveData && !liveBusy && (
            <>
              <div className="live-status-row">
                {(liveData.providers || []).map((p: any) => (
                  <span key={p.provider} className={`badge ${p.ok ? 'badge-ok' : (p.rate_limited ? 'badge-clay' : 'badge-soft')}`} title={p.error || (p.cached ? 'Cached result' : 'Live result')}>
                    {p.name}: {p.ok ? (p.cached ? 'cached' : 'ok') : (p.rate_limited ? 'rate limited' : 'unavailable')}
                  </span>
                ))}
                <small className="muted">{liveData.total} unique result{liveData.total === 1 ? '' : 's'}</small>
              </div>
              {liveData.all_failed ? (
                <EmptyState title="Live sources did not answer" text="All providers failed or are rate limited right now. Try again in a minute." />
              ) : liveData.results.length === 0 ? (
                <EmptyState title="No results" text="Try a different title, author or source." />
              ) : (
                <div className="ol-results">
                  {liveData.results.map((r: any) => (
                    <div key={`${r.provider}-${r.source_id}`} className="ol-row ol-row-live">
                      <BookCover book={{ title: r.title, author: r.author, cover_url: r.cover_url }} size="xs" />
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <strong>{r.title}</strong>
                        <small className="muted" style={{ display: 'block' }}>
                          {r.author} · {r.publication_year || 'Year unknown'}{r.page_count ? ` · ${r.page_count} pages` : ''} · {r.provider === 'openlibrary' ? 'Open Library' : r.provider === 'gutenberg' ? 'Project Gutenberg' : r.provider === 'googlebooks' ? 'Google Books' : 'Internet Archive'}
                          {r.also_on?.length ? ` · also on ${r.also_on.join(', ')}` : ''}
                        </small>
                        {r.description && <small className="muted clamp-2" style={{ display: 'block' }}>{r.description}</small>}
                        <div style={{ marginTop: '.25rem' }}><AvailabilityBadge item={r} full /></div>
                      </div>
                      <div className="row" style={{ flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                        {r.already_in_catalog ? (
                          <Link to={`/books/${r.book_id}`} className="btn btn-outline btn-sm" onClick={() => setLiveOpen(false)}>Open in catalog</Link>
                        ) : r.provider === 'openlibrary' ? (
                          <button className="btn btn-primary btn-sm" onClick={() => startImport(r)}><Plus size={14} /> Add to catalog</button>
                        ) : r.provider === 'gutenberg' && r.availability?.type === 'public_domain_epub' ? (
                          <button className="btn btn-primary btn-sm" onClick={() => startImport(r)}><Plus size={14} /> Add &amp; read</button>
                        ) : null}
                        {r.download_url && (
                          <a className="btn btn-outline btn-sm" href={r.download_url} target="_blank" rel="noreferrer">EPUB / PDF</a>
                        )}
                        {r.availability?.type === 'borrow' && r.borrow_url && (
                          <a className="btn btn-ghost btn-sm" href={r.borrow_url} target="_blank" rel="noreferrer">Borrow</a>
                        )}
                        <a className="btn btn-ghost btn-sm" href={r.external_url} target="_blank" rel="noreferrer">View source</a>
                        {r.purchase_url && (
                          <a className="btn btn-ghost btn-sm" href={r.purchase_url} target="_blank" rel="noreferrer">Buy</a>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
              {liveData.pages > 1 && (
                <div className="pagination-row">
                  <button className="btn btn-outline btn-sm" disabled={liveBusy || liveData.page <= 1} onClick={() => runLive(liveData.page - 1)}>Previous</button>
                  <small className="muted">Page {liveData.page} of {liveData.pages}</small>
                  <button className="btn btn-outline btn-sm" disabled={liveBusy || liveData.page >= liveData.pages} onClick={() => runLive(liveData.page + 1)}>Next</button>
                </div>
              )}
              <p className="muted" style={{ fontSize: '.78rem', margin: 0 }}>
                Google Books may be rate limited on some networks. When a source is unavailable, results from the other sources are still shown.
              </p>
            </>
          )}
        </div>
      </Modal>

      <Modal open={!!importTarget} onClose={() => setImportTarget(null)} title={importTarget ? `Add “${importTarget.title}”` : 'Add book'}>
        {importTarget && (
          <div className="stack-sm">
            <p className="muted" style={{ margin: 0 }}>
              {importTarget.provider === 'gutenberg' ? (
                <>LearnSphere will add the real Project Gutenberg metadata and a verified public-domain EPUB link. You can read the full text in LearnSphere.</>
              ) : (
                <>LearnSphere will fetch the real metadata and cover from Open Library and add a <strong>metadata-only</strong> entry.
                The full text stays on Open Library, with borrowing and bookstore links.</>
              )}
            </p>
            <div className="field">
              <label htmlFor="import-cat">Category</label>
              <select id="import-cat" className="input" value={importCat} onChange={(e) => setImportCat(e.target.value)}>
                {importCats.map((c) => <option key={c.slug} value={c.slug}>{c.name}{c.adult ? ' (18+)' : ''}</option>)}
              </select>
            </div>
            {importCat === 'self-help-and-personal-development' && (
              <div className="field">
                <label htmlFor="import-sub">Self-help subcategory</label>
                <select id="import-sub" className="input" value={importSub} onChange={(e) => setImportSub(e.target.value)}>
                  {subcats.map((sc) => <option key={sc.slug} value={sc.slug}>{sc.emoji} {sc.name}</option>)}
                </select>
              </div>
            )}
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button className="btn btn-ghost" onClick={() => setImportTarget(null)}>Cancel</button>
              <button className="btn btn-primary" onClick={doImport} disabled={importBusy}>{importBusy ? 'Adding…' : 'Add to catalog'}</button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
