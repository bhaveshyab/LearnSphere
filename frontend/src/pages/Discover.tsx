import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, BookOpen, Check, Plus, Search, Sparkles } from 'lucide-react'
import { api, errMsg } from '../api'
import { CourseCover, EmptyState, ErrorNote, Loading, ModeBadge, ProgressBar, fmtMinutes, useToast } from '../ui'

const SORTS = [
  { id: 'recommended', label: 'Recommended' },
  { id: 'popular', label: 'Most saved' },
  { id: 'newest', label: 'Newest' },
  { id: 'short', label: 'Shortest' },
]

export default function Discover() {
  const nav = useNavigate()
  const { toast } = useToast()
  const [data, setData] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [q, setQ] = useState('')
  const [category, setCategory] = useState('All')
  const [sort, setSort] = useState('recommended')
  const [saving, setSaving] = useState('')

  const load = useCallback(() => {
    setError('')
    const params = new URLSearchParams()
    if (q.trim()) params.set('q', q.trim())
    if (category !== 'All') params.set('category', category)
    params.set('sort', sort)
    api(`/api/discover?${params.toString()}`).then(setData).catch((e) => setError(errMsg(e)))
  }, [q, category, sort])

  useEffect(() => {
    const t = setTimeout(load, q ? 280 : 0)
    return () => clearTimeout(t)
  }, [load])

  const save = async (c: any) => {
    if (c.saved && c.saved_course_id) return nav(`/courses/${c.saved_course_id}`)
    setSaving(c.id)
    try {
      const saved = await api(`/api/courses/${c.id}/save`, { method: 'POST' })
      toast('Saved to your library. You can now track progress and take quizzes.')
      nav(`/courses/${saved.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setSaving('') }
  }

  const items: any[] = data?.courses || []
  const recIds: string[] = data?.recommended_ids || []
  const recommended = items.filter((c) => recIds.includes(c.id))

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Discover</h1>
          <p>Curated starter courses and public courses from the LearnSphere community.</p>
        </div>
      </div>

      <div className="search-row">
        <div style={{ position: 'relative', flex: 1, minWidth: 220 }}>
          <Search size={17} style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: '#887565' }} />
          <input className="input" style={{ paddingLeft: '2.2rem', width: '100%' }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search courses, topics or categories…" aria-label="Search Discover" />
        </div>
        <select className="input" style={{ width: 'auto' }} value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort courses">
          {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
      </div>

      <div className="cat-row">
        {(data?.categories || ['All']).map((c: string) => (
          <button key={c} className={`pill ${category === c ? 'active' : ''}`} onClick={() => setCategory(c)}>{c}</button>
        ))}
      </div>

      {error && <ErrorNote message={error} onRetry={load} />}
      {!data ? <Loading label="Finding courses…" /> : (
        <>
          {!q.trim() && category === 'All' && sort === 'recommended' && recommended.length > 0 && (
            <section style={{ marginBottom: '1.4rem' }}>
              <div className="section-title" style={{ marginTop: 0 }}>
                <h2><Sparkles size={19} style={{ verticalAlign: '-3px' }} /> Recommended for you</h2>
                {data.interests?.length > 0 && <small className="muted">Based on your interests: {data.interests.slice(0, 4).join(', ')}</small>}
              </div>
              <div className="grid grid-3">
                {recommended.map((c) => (
                  <div key={c.id} className="card" style={{ display: 'flex', flexDirection: 'column', gap: '.5rem', background: 'linear-gradient(160deg,#FBF3E6,#F5E9D9)' }}>
                    <div className="row">
                      <CourseCover emoji={c.emoji} color={c.cover_color} title={c.title} size="sm" />
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <strong className="clamp-2" style={{ fontSize: '.98rem' }}>{c.title}</strong>
                        <small className="muted">{c.author} · {c.category}</small>
                      </div>
                    </div>
                    <p className="muted clamp-3" style={{ fontSize: '.86rem', margin: 0 }}>{c.description}</p>
                    <div className="row-between" style={{ marginTop: 'auto' }}>
                      <small className="muted">{fmtMinutes(c.estimated_minutes)} · {c.difficulty}</small>
                      <button className="btn btn-primary btn-sm" onClick={() => save(c)} disabled={saving === c.id}>{saving === c.id ? 'Saving…' : c.saved ? 'Open' : <><Plus size={14} /> Save</>}</button>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          <div className="section-title">
            <h2>{q.trim() ? `Results for “${q.trim()}”` : category !== 'All' ? category : sort === 'recommended' ? 'All courses' : SORTS.find((s) => s.id === sort)?.label}</h2>
            <small className="muted">{items.length} course{items.length === 1 ? '' : 's'}</small>
          </div>

          {items.length === 0 ? (
            <EmptyState icon={<BookOpen size={40} />} title="No courses found" text="Try a different search, category or sort order." action={<button className="btn btn-outline" onClick={() => { setQ(''); setCategory('All') }}>Clear filters</button>} />
          ) : (
            <div className="course-grid">
              {items.map((c) => (
                <div key={c.id} className="course-card" style={{ cursor: 'default' }}>
                  <Link to={c.saved && c.saved_course_id ? `/courses/${c.saved_course_id}` : `/courses/${c.id}`} style={{ color: 'inherit', textDecoration: 'none' }}>
                    <CourseCover emoji={c.emoji} color={c.cover_color} title={c.title} size="md" />
                  </Link>
                  <div className="course-card-body">
                    <div className="row" style={{ gap: '.3rem' }}>
                      {c.is_curated && <span className="badge badge-curated">Curated</span>}
                      <ModeBadge mode={c.mode} />
                      {c.saved && <span className="badge badge-ok"><Check size={12} /> Saved</span>}
                      {c.is_public && <span className="badge badge-soft">Public</span>}
                    </div>
                    <Link to={c.saved && c.saved_course_id ? `/courses/${c.saved_course_id}` : `/courses/${c.id}`} style={{ color: 'inherit', textDecoration: 'none' }}>
                      <h3 className="course-card-title clamp-2">{c.title}</h3>
                    </Link>
                    <p className="muted clamp-2" style={{ fontSize: '.84rem', margin: 0 }}>{c.description || 'No description.'}</p>
                    <div className="muted" style={{ fontSize: '.78rem' }}>By {c.author} · {c.category} · {c.learners} learner{c.learners === 1 ? '' : 's'}</div>
                    {c.saved && c.progress_percent > 0 && <ProgressBar percent={c.progress_percent} />}
                    <div className="course-card-meta">
                      <span>{fmtMinutes(c.estimated_minutes)}</span><span>·</span><span>{c.difficulty}</span><span>·</span><span>{c.language?.toUpperCase()}</span>
                    </div>
                    <div className="row" style={{ marginTop: '.5rem' }}>
                      {c.saved && c.saved_course_id ? (
                        <Link to={`/courses/${c.saved_course_id}`} className="btn btn-olive btn-sm btn-block">Open my copy <ArrowRight size={14} /></Link>
                      ) : (
                        <button className="btn btn-primary btn-sm btn-block" onClick={() => save(c)} disabled={saving === c.id}>
                          {saving === c.id ? 'Saving…' : <><Plus size={14} /> {c.is_curated ? 'Save to my library' : 'Add to my library'}</>}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
          <p className="muted" style={{ fontSize: '.82rem', marginTop: '1.4rem' }}>
            Public courses are shared by their authors. Saved copies are yours: your progress, notes and quizzes stay private.
          </p>
        </>
      )}
    </div>
  )
}
