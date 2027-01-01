import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Check, Download, LogOut, RefreshCw, Save, SquarePen } from 'lucide-react'
import { api, download, errMsg, LANGUAGES } from '../api'
import { useAuth } from '../auth'
import { ErrorNote, Loading, Modal, ProgressBar, fmtMinutes, timeAgo, useToast } from '../ui'

const STYLES = ['interactive', 'reading', 'listening', 'mixed']
const LEVELS = ['beginner', 'intermediate', 'advanced']

export default function Profile() {
  const { user, profile, preferences, patchMe, logout, refresh } = useAuth()
  const nav = useNavigate()
  const { toast } = useToast()
  const [stats, setStats] = useState<any | null>(null)
  const [integrations, setIntegrations] = useState<any[] | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [editOpen, setEditOpen] = useState(false)
  const [name, setName] = useState(user?.name || '')
  const [bio, setBio] = useState(profile?.bio || '')
  const [avatarUrl, setAvatarUrl] = useState(user?.avatar_url || '')
  const [interests, setInterests] = useState((profile?.interests || []).join(', '))
  const [goals, setGoals] = useState((profile?.learning_goals || []).join(', '))
  const [pwOpen, setPwOpen] = useState(false)
  const [curPw, setCurPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [prefs, setPrefs] = useState<any>({
    daily_goal_minutes: 20, weekly_goal_days: 5, learning_language: 'en', ui_language: 'en', audio_language: 'en',
    learning_style: 'interactive', knowledge_level: 'beginner', auto_download: false, wifi_only_downloads: false,
    precache_count: 0, reduced_motion: false, email_reminders: false,
  })

  const load = useCallback(() => {
    setError('')
    api('/api/stats/profile').then((d) => {
      setStats(d)
      const p = d.profile || {}
      const pr = d.preferences || {}
      setPrefs({
        daily_goal_minutes: p.daily_goal_minutes || 20, weekly_goal_days: p.weekly_goal_days || 5,
        learning_language: p.learning_language || 'en', ui_language: p.ui_language || 'en', audio_language: p.audio_language || 'en',
        learning_style: p.learning_style || 'interactive', knowledge_level: p.knowledge_level || 'beginner',
        auto_download: !!pr.auto_download, wifi_only_downloads: !!pr.wifi_only_downloads, precache_count: pr.precache_count || 0,
        reduced_motion: !!pr.reduced_motion, email_reminders: !!pr.email_reminders,
      })
      setInterests((p.interests || []).join(', '))
      setGoals((p.learning_goals || []).join(', '))
      setName(d.profile?.name || ''); setBio(p.bio || ''); setAvatarUrl(d.profile?.avatar_url || '')
    }).catch((e) => setError(errMsg(e)))
    api('/api/integrations/status').then((d) => setIntegrations(d.integrations)).catch(() => undefined)
  }, [])
  useEffect(() => { load() }, [load])

  if (error && !stats) return <div><ErrorNote message={error} onRetry={load} /></div>
  if (!stats) return <Loading label="Loading your profile…" />

  const saveProfile = async () => {
    if (name.trim().length < 2) return toast('Name must be at least 2 characters.', 'error')
    setBusy('profile')
    try {
      const res = await api('/api/users/me', { method: 'PATCH', body: { name: name.trim(), bio, avatar_url: avatarUrl.trim() } })
      patchMe(res); toast('Profile updated.'); setEditOpen(false)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const saveLearning = async () => {
    setBusy('learning')
    try {
      const res = await api('/api/users/onboarding', {
        method: 'POST',
        body: {
          interests: interests.split(',').map((s: string) => s.trim()).filter(Boolean),
          learning_goals: goals.split(',').map((s: string) => s.trim()).filter(Boolean),
          learning_language: prefs.learning_language, ui_language: prefs.ui_language, audio_language: prefs.audio_language,
          learning_style: prefs.learning_style, knowledge_level: prefs.knowledge_level, daily_goal_minutes: prefs.daily_goal_minutes,
        },
      })
      patchMe(res); toast('Interests and goals saved.'); load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const savePrefs = async () => {
    setBusy('prefs')
    try {
      const res = await api('/api/users/preferences', { method: 'PUT', body: prefs })
      patchMe(res); toast('Preferences saved.'); load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const changePassword = async () => {
    if (newPw.length < 8) return toast('New password needs at least 8 characters.', 'error')
    setBusy('pw')
    try {
      await api('/api/users/change-password', { method: 'POST', body: { current_password: curPw, new_password: newPw } })
      toast('Password changed.'); setPwOpen(false); setCurPw(''); setNewPw('')
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const exportNotes = async (fmt: string) => {
    try {
      await download(`/api/exports/notes?format=${fmt}`, `learnsphere-notes.${fmt}`)
      toast('Notes downloaded.')
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const signOut = () => {
    logout()
    nav('/', { replace: true })
  }

  const maxMin = Math.max(10, ...(stats.weekly || []).map((d: any) => d.minutes || 0))
  const initial = (stats.profile?.name || 'L').slice(0, 1).toUpperCase()
  const set = (k: string, v: any) => setPrefs((p: any) => ({ ...p, [k]: v }))

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <h1>Your profile</h1>
          <p>Your progress, study preferences and connected tools.</p>
        </div>
        <div className="page-head-actions">
          <button className="btn btn-outline" onClick={() => setEditOpen(true)}><SquarePen size={16} /> Edit profile</button>
          <button className="btn btn-ghost" onClick={signOut}><LogOut size={16} /> Sign out</button>
        </div>
      </div>

      <section className="card profile-head">
        <div className="avatar avatar-lg">{stats.profile?.avatar_url ? <img src={stats.profile.avatar_url} alt="" /> : initial}</div>
        <div style={{ flex: 1, minWidth: 200 }}>
          <h2 style={{ marginBottom: '.15rem' }}>{stats.profile?.name}</h2>
          <div className="muted">{stats.profile?.email} · joined {new Date(stats.profile?.created_at).toLocaleDateString()}</div>
          {stats.profile?.bio && <p style={{ margin: '.4rem 0 0' }}>{stats.profile.bio}</p>}
          <div className="row" style={{ marginTop: '.5rem' }}>
            <span className="badge badge-hybrid">🔥 {stats.streak} day streak</span>
            <span className="badge badge-soft">Best: {stats.longest_streak} days</span>
            <span className="badge badge-soft">{stats.profile?.knowledge_level}</span>
            <span className="badge badge-soft">{stats.profile?.learning_style}</span>
            <span className="badge badge-curated">Learning in {LANGUAGES.find((l) => l.code === stats.profile?.learning_language)?.name || 'English'}</span>
          </div>
        </div>
        <div className="row">
          <button className="btn btn-outline btn-sm" onClick={() => { refresh(); load() }}><RefreshCw size={14} /> Refresh</button>
        </div>
      </section>

      <div className="grid grid-4">
        <div className="stat-card"><div><strong>{fmtMinutes(stats.total_minutes)}</strong><small>Total study time</small></div></div>
        <div className="stat-card"><div><strong>{stats.courses_completed}/{stats.courses_total}</strong><small>Courses completed</small></div></div>
        <div className="stat-card"><div><strong>{stats.quiz_average}%</strong><small>Quiz average · {stats.quizzes_taken} taken</small></div></div>
        <div className="stat-card"><div><strong>{Math.round(stats.flashcard_mastery)}%</strong><small>Flashcard mastery · {stats.flashcards_total} cards</small></div></div>
      </div>

      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <div className="stack">
          <div className="card">
            <h3>Study minutes — last 7 days</h3>
            <div className="week-chart">
              {(stats.weekly || []).map((d: any) => (
                <div key={d.date} className="week-col" title={`${d.date}: ${d.minutes} min`}>
                  <div className="week-bar" style={{ height: `${Math.max(5, Math.round((d.minutes / maxMin) * 88))}%` }} />
                  <small>{new Date(d.date + 'T12:00:00').toLocaleDateString(undefined, { weekday: 'short' }).slice(0, 2)}</small>
                </div>
              ))}
            </div>
            <div className="grid grid-2" style={{ marginTop: '.8rem' }}>
              <div className="kv"><span>Minutes (7 days)</span><span>{fmtMinutes((stats.weekly || []).reduce((n: number, d: any) => n + d.minutes, 0))}</span></div>
              <div className="kv"><span>Documents</span><span>{stats.documents_count}</span></div>
              <div className="kv"><span>Notes</span><span>{stats.notes_count}</span></div>
              <div className="kv"><span>Decks</span><span>{stats.decks_count}</span></div>
              <div className="kv"><span>Groups</span><span>{stats.groups_count}</span></div>
              <div className="kv"><span>Reviews done</span><span>{stats.reviews_total}</span></div>
            </div>
          </div>

          <div className="card">
            <h3>Subjects</h3>
            {stats.subject_progress?.length ? stats.subject_progress.map((s: any) => (
              <div key={s.subject} style={{ marginBottom: '.6rem' }}>
                <div className="row-between" style={{ fontSize: '.88rem', fontWeight: 700 }}><span>{s.subject}</span><span className="muted">{s.courses} course{s.courses === 1 ? '' : 's'} · {s.progress_percent}%</span></div>
                <ProgressBar percent={s.progress_percent} />
              </div>
            )) : <p className="muted" style={{ margin: 0 }}>Create courses to see subject progress.</p>}
          </div>

          <div className="card">
            <h3>Recent quiz attempts</h3>
            {stats.recent_attempts?.length ? stats.recent_attempts.slice(0, 6).map((a: any) => (
              <div key={a.id} className="activity-row">
                <div style={{ flex: 1, minWidth: 0 }}><strong style={{ display: 'block', fontSize: '.9rem' }} className="clamp-2">{a.quiz_title}</strong><small className="muted">{a.course_title || 'Quiz'} · {timeAgo(a.created_at)}</small></div>
                <span className={`badge ${a.percent >= 80 ? 'badge-ok' : a.percent >= 50 ? 'badge-hybrid' : 'badge-warn'}`}>{Math.round(a.percent)}%</span>
                <Link to={`/quiz/${a.quiz_id}`} className="btn btn-ghost btn-sm">Open</Link>
              </div>
            )) : <p className="muted" style={{ margin: 0 }}>No quiz attempts yet. Open a course and build a quiz.</p>}
          </div>

          <div className="card">
            <h3>Recent activity</h3>
            {stats.history?.length ? stats.history.slice(0, 8).map((h: any) => (
              <div key={h.id} className="activity-row">
                <div style={{ flex: 1, minWidth: 0 }}><strong style={{ fontSize: '.88rem' }}>{h.label}</strong>{h.title && <span className="muted"> · {h.title}</span>}</div>
                <small className="muted">{Math.round(h.minutes)} min · {timeAgo(h.created_at)}</small>
              </div>
            )) : <p className="muted" style={{ margin: 0 }}>No activity yet. Open a lesson to start.</p>}
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <h3>Learning preferences</h3>
            <div className="grid grid-2">
              <div className="field">
                <label htmlFor="p-daily">Daily goal (minutes)</label>
                <input id="p-daily" className="input" type="number" min={5} max={240} value={prefs.daily_goal_minutes} onChange={(e) => set('daily_goal_minutes', Math.max(5, Math.min(240, Number(e.target.value) || 5)))} />
              </div>
              <div className="field">
                <label htmlFor="p-weekly">Goal days per week</label>
                <select id="p-weekly" className="input" value={prefs.weekly_goal_days} onChange={(e) => set('weekly_goal_days', Number(e.target.value))}>
                  {[1, 2, 3, 4, 5, 6, 7].map((n) => <option key={n} value={n}>{n} day{n === 1 ? '' : 's'}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="p-level">Knowledge level</label>
                <select id="p-level" className="input" value={prefs.knowledge_level} onChange={(e) => set('knowledge_level', e.target.value)}>
                  {LEVELS.map((l) => <option key={l} value={l}>{l}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="p-style">Learning style</label>
                <select id="p-style" className="input" value={prefs.learning_style} onChange={(e) => set('learning_style', e.target.value)}>
                  {STYLES.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="p-lang">Learning language</label>
                <select id="p-lang" className="input" value={prefs.learning_language} onChange={(e) => { set('learning_language', e.target.value); set('audio_language', e.target.value) }}>
                  {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
                </select>
              </div>
              <div className="field">
                <label htmlFor="p-ui">App language</label>
                <select id="p-ui" className="input" value={prefs.ui_language} onChange={(e) => set('ui_language', e.target.value)}>
                  {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
                </select>
              </div>
            </div>
            <label className="check" style={{ marginBottom: '.4rem' }}><input type="checkbox" checked={prefs.reduced_motion} onChange={(e) => set('reduced_motion', e.target.checked)} /> Reduce motion in the app</label>
            <label className="check" style={{ marginBottom: '.4rem' }}><input type="checkbox" checked={prefs.auto_download} onChange={(e) => set('auto_download', e.target.checked)} /> Automatically save opened lessons for offline reading</label>
            <label className="check" style={{ marginBottom: '.9rem' }}><input type="checkbox" checked={prefs.wifi_only_downloads} onChange={(e) => set('wifi_only_downloads', e.target.checked)} /> Only download on Wi-Fi (browser permitting)</label>
            <button className="btn btn-primary btn-block" onClick={savePrefs} disabled={busy === 'prefs'}><Save size={16} /> {busy === 'prefs' ? 'Saving…' : 'Save preferences'}</button>
          </div>

          <div className="card">
            <h3>Interests and goals</h3>
            <div className="field">
              <label htmlFor="p-interests">Interests (comma separated)</label>
              <input id="p-interests" className="input" value={interests} onChange={(e) => setInterests(e.target.value)} placeholder="Biology, History, Study skills" />
            </div>
            <div className="field">
              <label htmlFor="p-goals">Learning goals (comma separated)</label>
              <input id="p-goals" className="input" value={goals} onChange={(e) => setGoals(e.target.value)} placeholder="Pass my exam, Learn a new skill" />
            </div>
            <button className="btn btn-outline btn-block" onClick={saveLearning} disabled={busy === 'learning'}><Check size={16} /> {busy === 'learning' ? 'Saving…' : 'Save interests and goals'}</button>
            <small className="muted" style={{ display: 'block', marginTop: '.5rem' }}>Interests shape Discover recommendations and the examples in your lessons.</small>
          </div>

          <div className="card">
            <h3>Account &amp; data</h3>
            <div className="stack-sm">
              <button className="btn btn-outline btn-block" onClick={() => setPwOpen(true)}>{user?.auth_provider === 'local' ? 'Change password' : `Signed in with ${user?.auth_provider}`}</button>
              <button className="btn btn-outline btn-block" onClick={() => exportNotes('md')}><Download size={16} /> Export my notes (Markdown)</button>
              <button className="btn btn-outline btn-block" onClick={() => exportNotes('json')}><Download size={16} /> Export my notes (JSON)</button>
              <button className="btn btn-danger btn-block" onClick={signOut}><LogOut size={16} /> Sign out</button>
            </div>
          </div>

          <div className="card">
            <h3>Connected tools</h3>
            {integrations === null ? <Loading label="Checking tools…" /> : integrations.map((i: any) => (
              <details key={i.id} style={{ padding: '.5rem 0', borderBottom: '1px solid var(--bg2)' }}>
                <summary style={{ cursor: 'pointer', fontWeight: 700, fontSize: '.92rem', display: 'flex', alignItems: 'center', gap: '.5rem' }}>
                  <span className={`badge ${i.status === 'connected' ? 'badge-ok' : i.status === 'ready' ? 'badge-soft' : 'badge-hybrid'}`}>{i.status === 'connected' ? 'Connected' : i.status === 'ready' ? 'Ready' : 'Needs setup'}</span>
                  {i.name}
                </summary>
                <p className="muted" style={{ margin: '.4rem 0 .2rem', fontSize: '.85rem' }}>{i.detail}</p>
                <p className="muted" style={{ margin: 0, fontSize: '.8rem' }}><strong>Setup:</strong> {i.setup}</p>
              </details>
            ))}
            <p className="muted" style={{ fontSize: '.8rem', margin: '.7rem 0 0' }}>Server configuration lives in <code>backend/.env</code>. See README for each provider.</p>
          </div>
        </div>
      </div>

      <Modal open={editOpen} onClose={() => setEditOpen(false)} title="Edit profile">
        <div className="field"><label htmlFor="e-name">Name</label><input id="e-name" className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} /></div>
        <div className="field"><label htmlFor="e-bio">Bio</label><textarea id="e-bio" className="input" value={bio} onChange={(e) => setBio(e.target.value)} placeholder="A short line about what you are learning" maxLength={1000} /></div>
        <div className="field"><label htmlFor="e-avatar">Avatar image URL (optional)</label><input id="e-avatar" className="input" value={avatarUrl} onChange={(e) => setAvatarUrl(e.target.value)} placeholder="https://…" /></div>
        <button className="btn btn-primary btn-block" onClick={saveProfile} disabled={busy === 'profile'}>{busy === 'profile' ? 'Saving…' : 'Save profile'}</button>
      </Modal>

      <Modal open={pwOpen} onClose={() => setPwOpen(false)} title="Change password">
        {user?.auth_provider !== 'local' ? (
          <p className="muted">This account signs in with {user?.auth_provider}. Password change is not available here.</p>
        ) : (
          <>
            <div className="field"><label htmlFor="pw-cur">Current password</label><input id="pw-cur" className="input" type="password" value={curPw} onChange={(e) => setCurPw(e.target.value)} autoComplete="current-password" /></div>
            <div className="field"><label htmlFor="pw-new">New password</label><input id="pw-new" className="input" type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} autoComplete="new-password" /></div>
            <button className="btn btn-primary btn-block" onClick={changePassword} disabled={busy === 'pw'}>{busy === 'pw' ? 'Saving…' : 'Change password'}</button>
          </>
        )}
      </Modal>
    </div>
  )
}
