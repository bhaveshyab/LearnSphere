import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  BookMarked, BookOpen, Clock, Flame, FolderPlus, Heart, Library, Plus, Settings, Target, Trash2, X,
} from 'lucide-react'
import { api, errMsg } from '../../api'
import { EmptyState, ErrorNote, Loading, Modal, ProgressBar, useToast } from '../../ui'
import { AgeGateModal, BookCard, ShelfStatusSelect } from './shared'

const TABS = [
  { id: 'currently_reading', label: 'Currently reading' },
  { id: 'want_to_read', label: 'Want to read' },
  { id: 'finished', label: 'Finished' },
  { id: 'favourites', label: 'Favourites' },
  { id: 'abandoned', label: 'Abandoned' },
] as const

type TabId = typeof TABS[number]['id']

export default function Bookshelf() {
  const { toast } = useToast()
  const [data, setData] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<TabId | 'collections'>('currently_reading')
  const [activeColl, setActiveColl] = useState<any | null>(null)
  const [gateOpen, setGateOpen] = useState(false)
  const [goalOpen, setGoalOpen] = useState(false)
  const [goalMinutes, setGoalMinutes] = useState(600)
  const [goalBooks, setGoalBooks] = useState(2)
  const [collOpen, setCollOpen] = useState(false)
  const [collName, setCollName] = useState('')
  const [collDesc, setCollDesc] = useState('')
  const [collBusy, setCollBusy] = useState(false)
  const [busyId, setBusyId] = useState('')

  const load = useCallback(() => {
    setError('')
    api('/api/books/shelf').then((d) => {
      setData(d)
      setGoalMinutes(d.stats?.monthly_goal_minutes || 600)
      setGoalBooks(d.stats?.monthly_goal_books || 2)
    }).catch((e) => setError(errMsg(e)))
  }, [])

  useEffect(() => { load() }, [load])

  const openCollection = async (coll: any) => {
    setBusyId(coll.id)
    try {
      const full = await api(`/api/books/collections/${coll.id}`)
      setActiveColl(full)
      setTab('collections')
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusyId('') }
  }

  const reloadActiveColl = async (collId: string) => {
    try {
      const full = await api(`/api/books/collections/${collId}`)
      setActiveColl(full)
    } catch { /* collection may be gone */ }
  }

  const setStatus = async (book: any, status: string) => {
    if (!status) return
    try {
      await api(`/api/books/${book.id}/shelf`, { method: 'PUT', body: { status } })
      toast('Bookshelf updated.')
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const toggleFav = async (book: any) => {
    try {
      await api(`/api/books/${book.id}/shelf`, { method: 'PUT', body: { is_favourite: !book.is_favourite } })
      toast(book.is_favourite ? 'Removed from favourites.' : 'Added to favourites.')
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const removeFromShelf = async (book: any) => {
    try {
      await api(`/api/books/${book.id}/shelf`, { method: 'DELETE' })
      toast(`Removed “${book.title}” from your bookshelf.`)
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const saveGoal = async () => {
    try {
      await api('/api/books/reader/profile', {
        method: 'PUT',
        body: { monthly_goal_minutes: Math.max(30, Number(goalMinutes) || 600), monthly_goal_books: Math.max(1, Number(goalBooks) || 2) },
      })
      toast('Monthly reading goal updated.')
      setGoalOpen(false)
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const toggleAdult = async () => {
    const reader = data?.reader
    if (!reader) return
    if (!reader.adult_verified) {
      if (reader.hide_adult === false) return
      setGateOpen(true)
      return
    }
    try {
      if (reader.hide_adult) {
        await api('/api/books/reader/profile', { method: 'PUT', body: { hide_adult: false } })
        toast('Adult categories are now visible.')
      } else {
        await api('/api/books/reader/hide-adult', { method: 'POST' })
        toast('Adult content is hidden.')
      }
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const createCollection = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!collName.trim()) return
    setCollBusy(true)
    try {
      const coll = await api('/api/books/collections', { method: 'POST', body: { name: collName.trim(), description: collDesc.trim() } })
      toast(`Collection “${coll.name}” created.`)
      setCollName('')
      setCollDesc('')
      setCollOpen(false)
      load()
      openCollection(coll)
    } catch (err) { toast(errMsg(err), 'error') } finally { setCollBusy(false) }
  }

  const deleteCollection = async (collId: string) => {
    try {
      await api(`/api/books/collections/${collId}`, { method: 'DELETE' })
      toast('Collection deleted.')
      setActiveColl(null)
      setTab('collections')
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const removeFromCollection = async (collId: string, bookId: string) => {
    try {
      await api(`/api/books/collections/${collId}/books/${bookId}`, { method: 'DELETE' })
      toast('Removed from collection.')
      reloadActiveColl(collId)
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  if (error && !data) return <div className="stack"><ErrorNote message={error} onRetry={load} /></div>
  if (!data) return <Loading label="Opening your bookshelf…" />

  const stats = data.stats || {}
  const reader = data.reader || {}
  const tabList: any[] = data[tab === 'collections' ? 'currently_reading' : tab] || []

  return (
    <div className="bookshelf-page">
      <div className="page-head">
        <div>
          <div className="rec-eyebrow">Private to you</div>
          <h1><BookMarked size={26} style={{ verticalAlign: '-4px' }} /> My Bookshelf</h1>
          <p className="muted">Your reading lists, notes and progress. Other users cannot see this page.</p>
        </div>
        <div className="row">
          <button className="btn btn-ghost btn-sm" onClick={() => setGoalOpen(true)}><Target size={15} /> Reading goal</button>
          <Link to="/books" className="btn btn-ghost btn-sm"><Library size={15} /> Find books</Link>
        </div>
      </div>

      <section className="reading-stat-grid">
        <div className="reading-stat"><BookOpen size={18} /><div><strong>{stats.total_books_read ?? 0}</strong><small>Books read</small></div></div>
        <div className="reading-stat"><BookMarked size={18} /><div><strong>{Math.round(stats.pages_read ?? 0)}</strong><small>Pages read</small></div></div>
        <div className="reading-stat"><Flame size={18} /><div><strong>{stats.reading_streak ?? 0} day{(stats.reading_streak ?? 0) === 1 ? '' : 's'}</strong><small>Reading streak</small></div></div>
        <div className="reading-stat"><Clock size={18} /><div><strong>{stats.reading_minutes ?? 0} min</strong><small>Total reading time</small></div></div>
      </section>

      <section className="card goal-card">
        <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
          <div>
            <div className="rec-eyebrow">This month</div>
            <h3 style={{ margin: '.15rem 0' }}>Monthly goal</h3>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={() => setGoalOpen(true)}><Settings size={14} /> Edit goal</button>
        </div>
        <div className="goal-cols">
          <div>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <small>Reading time</small>
              <small>{stats.month_minutes ?? 0} / {stats.monthly_goal_minutes ?? 600} min</small>
            </div>
            <ProgressBar percent={stats.monthly_goal_percent ?? 0} tone="olive" />
          </div>
          <div>
            <div className="row" style={{ justifyContent: 'space-between' }}>
              <small>Books finished</small>
              <small>{stats.month_books_finished ?? 0} / {stats.monthly_goal_books ?? 2} books</small>
            </div>
            <ProgressBar percent={stats.monthly_books_percent ?? 0} tone="gold" />
          </div>
        </div>
        <div className="adult-pref-row">
          <div>
            <strong style={{ fontSize: '.92rem' }}>Adult content (18+)</strong>
            <div className="muted" style={{ fontSize: '.82rem' }}>
              {reader.adult_allowed ? 'Visible in the bookstore.' : reader.adult_verified ? 'Hidden from the bookstore.' : 'Hidden. Confirm your age to turn it on.'}
              {!reader.adult_allowed && (data.hidden_adult_count ?? 0) > 0 ? ` ${data.hidden_adult_count} adult book${data.hidden_adult_count === 1 ? '' : 's'} on your shelf are hidden.` : ''}
            </div>
          </div>
          <button className={`btn btn-sm ${reader.adult_allowed ? 'btn-clay' : 'btn-ghost'}`} onClick={toggleAdult}>
            {reader.adult_allowed ? 'Hide 18+ content' : 'Show 18+ content'}
          </button>
        </div>
      </section>

      <div className="shelf-tabs" role="tablist" aria-label="Bookshelf sections">
        {TABS.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} className={`shelf-tab ${tab === t.id ? 'active' : ''}`} onClick={() => { setTab(t.id); setActiveColl(null) }}>
            {t.label} <span className="shelf-tab-count">{(data[t.id] || []).length}</span>
          </button>
        ))}
        <button role="tab" aria-selected={tab === 'collections'} className={`shelf-tab ${tab === 'collections' ? 'active' : ''}`} onClick={() => setTab('collections')}>
          Collections <span className="shelf-tab-count">{(data.collections || []).length}</span>
        </button>
      </div>

      {tab !== 'collections' && (
        tabList.length === 0 ? (
          <EmptyState
            icon="📚"
            title={tab === 'currently_reading' ? 'No book in progress' : tab === 'want_to_read' ? 'Your reading list is empty' : tab === 'finished' ? 'No finished books yet' : tab === 'favourites' ? 'No favourites yet' : 'Nothing abandoned'}
            text={tab === 'currently_reading' ? 'Open a book and start reading. It will appear here automatically.' : 'Browse the bookstore and add books to your shelf.'}
            action={<Link to="/books" className="btn btn-primary btn-sm">Browse books</Link>}
          />
        ) : (
          <div className="book-grid">
            {tabList.map((b) => (
              <div key={b.id} className="shelf-book">
                <BookCard book={b} onFavourite={toggleFav} />
                <div className="shelf-book-actions">
                  <ShelfStatusSelect value={b.shelf_status || null} onChange={(v) => setStatus(b, v)} />
                  <div className="row" style={{ gap: '.3rem' }}>
                    {b.can_read_in_app && <Link to={`/books/${b.id}/read`} className="btn btn-accent btn-sm" style={{ flex: 1, justifyContent: 'center' }}><BookOpen size={14} /> {b.progress_percent > 0 ? 'Continue' : 'Read'}</Link>}
                    <button className="icon-btn" title="Remove from bookshelf" aria-label="Remove from bookshelf" onClick={() => removeFromShelf(b)}><Trash2 size={15} /></button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )
      )}

      {tab === 'collections' && !activeColl && (
        <>
          <div className="row" style={{ justifyContent: 'space-between', margin: '1rem 0 .6rem' }}>
            <h3 style={{ margin: 0 }}>Your collections</h3>
            <button className="btn btn-primary btn-sm" onClick={() => setCollOpen(true)}><FolderPlus size={15} /> New collection</button>
          </div>
          {(data.collections || []).length === 0 ? (
            <EmptyState icon="🗂️" title="No collections yet" text="Group books by mood, topic or reading challenge." action={<button className="btn btn-primary btn-sm" onClick={() => setCollOpen(true)}><Plus size={15} /> Create a collection</button>} />
          ) : (
            <div className="collection-grid">
              {data.collections.map((c: any) => (
                <button key={c.id} className="collection-card" onClick={() => openCollection(c)} disabled={busyId === c.id}>
                  <div className="collection-icon"><Library size={20} /></div>
                  <strong>{c.name}</strong>
                  <small className="muted">{c.book_count} book{c.book_count === 1 ? '' : 's'}</small>
                  {c.description && <p className="muted clamp-2" style={{ margin: 0, fontSize: '.82rem' }}>{c.description}</p>}
                </button>
              ))}
            </div>
          )}
        </>
      )}

      {tab === 'collections' && activeColl && (
        <div className="stack">
          <div className="row" style={{ justifyContent: 'space-between', flexWrap: 'wrap', marginTop: '.8rem' }}>
            <div>
              <button className="btn btn-ghost btn-sm" onClick={() => setActiveColl(null)}>← All collections</button>
              <h3 style={{ margin: '.3rem 0 0' }}>{activeColl.name} <span className="muted" style={{ fontWeight: 500, fontSize: '.9rem' }}>· {activeColl.books?.length || 0} book{(activeColl.books?.length || 0) === 1 ? '' : 's'}</span></h3>
              {activeColl.description && <p className="muted" style={{ margin: '.2rem 0 0' }}>{activeColl.description}</p>}
            </div>
            <button className="btn btn-ghost btn-sm" onClick={() => deleteCollection(activeColl.id)}><Trash2 size={14} /> Delete collection</button>
          </div>
          {(activeColl.books || []).length === 0 ? (
            <EmptyState icon="📖" title="This collection is empty" text="Open any book and use “Add to collection” on its page." action={<Link to="/books" className="btn btn-primary btn-sm">Browse books</Link>} />
          ) : (
            <div className="book-grid">
              {(activeColl.books || []).map((b: any) => (
                <div key={b.id} className="shelf-book">
                  <BookCard book={b} onFavourite={toggleFav} />
                  <div className="shelf-book-actions">
                    <button className="btn btn-ghost btn-sm btn-block" onClick={() => removeFromCollection(activeColl.id, b.id)}><X size={14} /> Remove from collection</button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      <Modal open={goalOpen} onClose={() => setGoalOpen(false)} title="Monthly reading goal">
        <div className="stack-sm">
          <label className="field">
            <span>Minutes per month</span>
            <input className="input" type="number" min={30} max={20000} value={goalMinutes} onChange={(e) => setGoalMinutes(Number(e.target.value))} />
          </label>
          <label className="field">
            <span>Books per month</span>
            <input className="input" type="number" min={1} max={100} value={goalBooks} onChange={(e) => setGoalBooks(Number(e.target.value))} />
          </label>
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <button className="btn btn-ghost" onClick={() => setGoalOpen(false)}>Cancel</button>
            <button className="btn btn-primary" onClick={saveGoal}>Save goal</button>
          </div>
        </div>
      </Modal>

      <Modal open={collOpen} onClose={() => setCollOpen(false)} title="New collection">
        <form className="stack-sm" onSubmit={createCollection}>
          <label className="field">
            <span>Name</span>
            <input className="input" value={collName} onChange={(e) => setCollName(e.target.value)} placeholder="e.g. Cosy winter reads" maxLength={100} autoFocus />
          </label>
          <label className="field">
            <span>Description (optional)</span>
            <input className="input" value={collDesc} onChange={(e) => setCollDesc(e.target.value)} placeholder="What is this collection for?" maxLength={500} />
          </label>
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <button type="button" className="btn btn-ghost" onClick={() => setCollOpen(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={collBusy || !collName.trim()}>{collBusy ? 'Creating…' : 'Create collection'}</button>
          </div>
        </form>
      </Modal>

      <AgeGateModal open={gateOpen} onClose={() => setGateOpen(false)} onVerified={load} />

      <p className="muted" style={{ fontSize: '.82rem', marginTop: '1.4rem' }}>
        <Heart size={13} style={{ verticalAlign: '-2px' }} /> Your bookshelf, journal and reading stats are private. Only you can see them.
      </p>
    </div>
  )
}
