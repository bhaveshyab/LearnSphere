import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, BookOpen, CheckCircle2, Clock, Flame, Layers, Play, Plus, Sparkles, Target, Upload } from 'lucide-react'
import { api, errMsg } from '../api'
import { useAuth } from '../auth'
import { CourseCover, ErrorNote, Lumi, Loading, ModeBadge, ProgressBar, ProgressRing, fmtMinutes, timeAgo, useToast } from '../ui'

export default function Home() {
  const { user, profile } = useAuth()
  const nav = useNavigate()
  const { toast } = useToast()
  const [data, setData] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [actionOpen, setActionOpen] = useState(false)
  const [reflection, setReflection] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () => {
    setError('')
    api('/api/stats/dashboard').then(setData).catch((e) => setError(errMsg(e)))
  }
  useEffect(() => { load() }, [])

  if (error && !data) return <div className="stack"><ErrorNote message={error} onRetry={load} /></div>
  if (!data) return <Loading label="Loading your dashboard…" />

  const rec = data.recommendation || {}
  const hour = new Date().getHours()
  const hello = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
  const maxMin = Math.max(10, ...data.weekly.map((d: any) => d.minutes || 0))
  const firstName = (user?.name || data.greeting_name || 'learner').split(' ')[0]

  const completeAction = async () => {
    setBusy(true)
    try {
      await api(`/api/actions/${data.suggested_action.action_id}/complete`, { method: 'POST', body: { reflection } })
      toast('Practical action saved. Nice work!')
      setActionOpen(false)
      setReflection('')
      load()
    } catch (e) {
      toast(errMsg(e), 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack">
      <section className="hero-card">
        <div>
          <p className="rec-eyebrow" style={{ color: '#F3D9B5' }}>{hello}, {firstName} 👋</p>
          <h1>{data.daily_goal_percent >= 100 ? 'Daily goal complete!' : data.today_minutes > 0 ? 'Keep going — you are on a roll.' : 'Ready for a few minutes of learning?'}</h1>
          <p>{data.flashcards_due > 0 ? `${data.flashcards_due} flashcard${data.flashcards_due === 1 ? '' : 's'} are due today.` : 'Your reviews are clear for now.'} {data.in_progress_courses.length ? `You have ${data.in_progress_courses.length} course${data.in_progress_courses.length === 1 ? '' : 's'} in progress.` : 'Start a new course from your material.'}</p>
          <div className="stat-row">
            <div className="hero-stat"><strong>{data.streak}</strong><small>day streak 🔥</small></div>
            <div className="hero-stat"><strong>{Math.round(data.today_minutes)}</strong><small>minutes today</small></div>
            <div className="hero-stat"><strong>{fmtMinutes(data.total_minutes)}</strong><small>total study time</small></div>
          </div>
        </div>
        <div className="hero-goal">
          <div className="goal-bubble">
            <ProgressRing percent={data.daily_goal_percent} size={104} label={`${Math.round(data.daily_goal_percent)}%`} sublabel="daily goal" />
            <p>{Math.round(data.today_minutes)} / {data.daily_goal_minutes} min</p>
          </div>
        </div>
      </section>

      {data.recommendation && (
        <section className="card">
          <div className="rec-card">
            <CourseCover emoji={rec.emoji} title={rec.course_title || 'rec'} size="sm" />
            <div className="rec-text">
              <div className="rec-eyebrow">{rec.type === 'discover' ? 'Up next · Discover' : rec.type === 'import' ? 'Up next' : 'Continue learning'}</div>
              <h3 style={{ marginBottom: '.15rem' }}>{rec.type === 'lesson' ? rec.lesson_title : rec.course_title || 'Import your first material'}</h3>
              <p className="muted" style={{ margin: 0 }}>{rec.type === 'lesson' ? `${rec.course_title} · ${rec.reason}` : rec.reason}</p>
            </div>
            {rec.type === 'lesson' && (
              <Link to={`/lessons/${rec.lesson_id}`} className="btn btn-primary"><Play size={17} /> Start lesson</Link>
            )}
            {rec.type === 'discover' && (
              <Link to="/discover" className="btn btn-primary">Open Discover <ArrowRight size={17} /></Link>
            )}
            {rec.type === 'import' && (
              <Link to="/create" className="btn btn-primary"><Plus size={17} /> Create a course</Link>
            )}
          </div>
        </section>
      )}

      <div className="grid grid-4">
        <div className="stat-card"><div className="stat-icon" style={{ background: 'rgba(212,155,83,.22)', color: '#8a5c1e' }}><Flame size={22} /></div><div><strong>{data.streak}</strong><small>Day streak · best {data.longest_streak}</small></div></div>
        <div className="stat-card"><div className="stat-icon" style={{ background: 'rgba(120,145,108,.2)', color: '#4c6144' }}><Layers size={22} /></div><div><strong>{data.flashcards_due}</strong><small>Cards due · {data.flashcards_total} total</small></div></div>
        <div className="stat-card"><div className="stat-icon" style={{ background: 'rgba(185,104,88,.18)', color: '#8f4436' }}><BookOpen size={22} /></div><div><strong>{data.completed_courses}/{data.total_courses}</strong><small>Courses completed</small></div></div>
        <div className="stat-card"><div className="stat-icon" style={{ background: 'rgba(111,78,55,.14)', color: '#6F4E37' }}><Clock size={22} /></div><div><strong>{fmtMinutes(data.weekly_minutes)}</strong><small>This week · {data.active_days_this_week}/{data.weekly_goal_days} active days</small></div></div>
      </div>

      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <section className="card">
          <div className="row-between" style={{ marginBottom: '.4rem' }}>
            <h3 style={{ margin: 0 }}>This week</h3>
            <small className="muted">{data.active_days_this_week} of {data.weekly_goal_days} goal days</small>
          </div>
          <div className="week-chart">
            {data.weekly.map((d: any) => (
              <div key={d.date} className="week-col" title={`${d.date}: ${d.minutes} min`}>
                <div className={`week-bar ${d.date === data.today ? 'today' : ''}`} style={{ height: `${Math.max(5, Math.round((d.minutes / maxMin) * 88))}%` }} />
                <small>{new Date(d.date + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short' }).slice(0, 2)}</small>
              </div>
            ))}
          </div>
          <p className="muted" style={{ margin: '.6rem 0 0', fontSize: '.84rem' }}>Bars show real study minutes from lessons, quizzes, reviews and actions.</p>
        </section>

        <section className="card">
          <div className="row-between" style={{ marginBottom: '.4rem' }}>
            <h3 style={{ margin: 0 }}>Quick actions</h3>
          </div>
          <div className="stack-sm">
            <Link to="/create" className="btn btn-primary btn-block" style={{ justifyContent: 'flex-start' }}><Upload size={18} /> Turn material into a course</Link>
            <Link to="/flashcards" className="btn btn-olive btn-block" style={{ justifyContent: 'flex-start' }}><Layers size={18} /> Review due flashcards {data.flashcards_due > 0 ? `(${data.flashcards_due})` : ''}</Link>
            <Link to="/tutor" className="btn btn-outline btn-block" style={{ justifyContent: 'flex-start' }}><Sparkles size={18} /> Ask Lumi a question</Link>
            <Link to="/discover" className="btn btn-outline btn-block" style={{ justifyContent: 'flex-start' }}><BookOpen size={18} /> Browse Discover</Link>
          </div>
        </section>
      </div>

      {data.in_progress_courses.length > 0 && (
        <section>
          <div className="section-title">
            <h2>Continue learning</h2>
            <Link to="/library" className="btn btn-ghost btn-sm">All courses <ArrowRight size={15} /></Link>
          </div>
          <div className="course-grid">
            {data.in_progress_courses.map((c: any) => (
              <Link key={c.id} to={`/courses/${c.id}`} className="course-card">
                <CourseCover emoji={c.emoji} color={c.cover_color} title={c.title} size="md" />
                <div className="course-card-body">
                  <h3 className="course-card-title clamp-2">{c.title}</h3>
                  <div className="row" style={{ gap: '.3rem' }}><ModeBadge mode={c.mode} /><span className="badge badge-soft">{c.category}</span></div>
                  <div style={{ marginTop: '.4rem' }}>
                    <ProgressBar percent={c.progress_percent} />
                    <small className="muted">{c.completed_lessons} of {c.total_lessons} lessons · {Math.round(c.progress_percent)}%</small>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}

      {data.suggested_action && (
        <section className="card">
          <div className="rec-card">
            <div className="stat-icon" style={{ background: 'rgba(212,155,83,.22)', color: '#8a5c1e', width: 52, height: 52 }}><Target size={24} /></div>
            <div className="rec-text">
              <div className="rec-eyebrow">Practical action</div>
              <h3 style={{ marginBottom: '.15rem' }}>{data.suggested_action.title}</h3>
              <p className="muted" style={{ margin: 0 }}>{data.suggested_action.description}</p>
            </div>
            <div className="row">
              <button className="btn btn-outline btn-sm" onClick={() => nav(`/lessons/${data.suggested_action.lesson_id}`)}>Open lesson</button>
              <button className="btn btn-olive btn-sm" onClick={() => setActionOpen(true)}><CheckCircle2 size={16} /> I did it</button>
            </div>
          </div>
        </section>
      )}

      {data.recent_lessons.length > 0 && (
        <section className="card">
          <h3>Recently opened lessons</h3>
          <div>
            {data.recent_lessons.map((l: any) => (
              <Link key={l.lesson_id + l.updated_at} to={`/lessons/${l.lesson_id}`} className="list-item" style={{ color: 'inherit', textDecoration: 'none' }}>
                <CourseCover emoji={l.emoji} color={l.cover_color} title={l.course_title} size="sm" />
                <div className="grow">
                  <strong>{l.lesson_title}</strong>
                  <small>{l.course_title} · {timeAgo(l.updated_at)}</small>
                </div>
                {l.status === 'completed' ? <span className="badge badge-ok"><CheckCircle2 size={12} /> Done</span> : <span className="badge badge-soft">{Math.round(l.progress_percent || 0)}%</span>}
              </Link>
            ))}
          </div>
        </section>
      )}

      {(!profile?.interests || profile.interests.length === 0) && (
        <div className="card" style={{ display: 'flex', gap: '1rem', alignItems: 'center', flexWrap: 'wrap' }}>
          <Lumi size={74} mood="think" />
          <div style={{ flex: 1, minWidth: 200 }}>
            <strong>Tell Lumi what you like to learn</strong>
            <p className="muted" style={{ margin: 0 }}>Add interests so Discover can recommend the right starter courses.</p>
          </div>
          <Link to="/profile" className="btn btn-outline">Edit interests</Link>
        </div>
      )}

      {actionOpen && data.suggested_action && (
        <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setActionOpen(false) }}>
          <div className="modal" role="dialog" aria-modal="true">
            <div className="modal-head"><h3>{data.suggested_action.title}</h3><button className="icon-btn" onClick={() => setActionOpen(false)} aria-label="Close">×</button></div>
            <div className="modal-body">
              <p className="muted">{data.suggested_action.description}</p>
              <div className="field">
                <label htmlFor="act-reflect">Short reflection (optional)</label>
                <textarea id="act-reflect" className="input" value={reflection} onChange={(e) => setReflection(e.target.value)} placeholder="What did you notice? What will you do differently?" />
              </div>
              <button className="btn btn-primary btn-block" onClick={completeAction} disabled={busy}>{busy ? 'Saving…' : 'Mark as done'}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
