import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Check, Copy, Flame, LogOut, Plus, RefreshCw, Share2, Target, Trash2, Users } from 'lucide-react'
import { api, errMsg } from '../api'
import { CourseCover, EmptyState, ErrorNote, Loading, Modal, ProgressBar, fmtMinutes, timeAgo, useToast } from '../ui'

export default function Groups() {
  const nav = useNavigate()
  const { toast } = useToast()
  const [groups, setGroups] = useState<any[] | null>(null)
  const [error, setError] = useState('')
  const [modal, setModal] = useState<'create' | 'join' | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [subject, setSubject] = useState('General')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    setError('')
    api('/api/groups').then((d) => setGroups(d.groups)).catch((e) => setError(errMsg(e)))
  }, [])
  useEffect(() => { load() }, [load])

  const createGroup = async () => {
    if (name.trim().length < 2) return toast('Give your group a name.', 'error')
    setBusy(true)
    try {
      const g = await api('/api/groups', { method: 'POST', body: { name: name.trim(), description: description.trim(), subject: subject.trim() || 'General', is_private: true } })
      toast('Study group created.')
      setModal(null); setName(''); setDescription(''); setSubject('General')
      nav(`/groups/${g.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy(false) }
  }

  const joinGroup = async () => {
    if (code.trim().length < 4) return toast('Enter the invite code from your group.', 'error')
    setBusy(true)
    try {
      const g = await api('/api/groups/join', { method: 'POST', body: { invite_code: code.trim().toUpperCase() } })
      toast(`You joined ${g.name}.`)
      setModal(null); setCode('')
      nav(`/groups/${g.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy(false) }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Study groups</h1>
          <p>Learn together. Share courses, notes and challenges, and keep a group streak.</p>
        </div>
        <div className="page-head-actions">
          <button className="btn btn-outline" onClick={() => setModal('join')}>Join with a code</button>
          <button className="btn btn-primary" onClick={() => setModal('create')}><Plus size={17} /> New group</button>
        </div>
      </div>

      {error && <ErrorNote message={error} onRetry={load} />}
      {!groups ? <Loading /> : groups.length === 0 ? (
        <EmptyState icon={<Users size={42} />} title="No study groups yet" text="Create a group and invite classmates with a code, or join a group with a code you received."
          action={<div className="row" style={{ justifyContent: 'center' }}><button className="btn btn-primary" onClick={() => setModal('create')}><Plus size={16} /> New group</button><button className="btn btn-outline" onClick={() => setModal('join')}>Join with a code</button></div>} />
      ) : (
        <div className="grid grid-3">
          {groups.map((g) => (
            <Link key={g.id} to={`/groups/${g.id}`} className="course-card group-card" style={{ padding: '1.1rem' }}>
              <div className="row-between">
                <div className="row">
                  <span className="lesson-state" style={{ background: '#EFE4D4' }}><Users size={18} /></span>
                  <div><strong>{g.name}</strong><div className="muted" style={{ fontSize: '.78rem' }}>{g.subject} · {g.member_count} member{g.member_count === 1 ? '' : 's'}</div></div>
                </div>
                {g.role === 'owner' && <span className="badge badge-curated">Owner</span>}
              </div>
              {g.description && <p className="muted clamp-2" style={{ fontSize: '.86rem', margin: '.3rem 0 0' }}>{g.description}</p>}
              {g.shared_courses?.length > 0 && (
                <div className="row" style={{ gap: '.3rem', marginTop: '.2rem' }}>
                  {g.shared_courses.map((c: any) => <span key={c.id} className="badge badge-soft">{c.emoji || '📘'} {c.title.slice(0, 22)}{c.title.length > 22 ? '…' : ''}</span>)}
                </div>
              )}
              <div className="course-card-meta">
                <span><Flame size={13} style={{ verticalAlign: '-2px' }} /> {g.group_streak} day streak</span>
                <span>·</span>
                <span>{g.shared_count} shared</span>
                <span>·</span>
                <span>Code <span className="invite-code" style={{ fontSize: '.76rem', padding: '.05rem .4rem' }}>{g.invite_code}</span></span>
              </div>
            </Link>
          ))}
        </div>
      )}

      <Modal open={modal === 'create'} onClose={() => setModal(null)} title="Create a study group">
        <div className="field"><label htmlFor="g-name">Group name</label><input id="g-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Biology Study Circle" maxLength={120} /></div>
        <div className="field"><label htmlFor="g-subject">Subject</label><input id="g-subject" className="input" value={subject} onChange={(e) => setSubject(e.target.value)} placeholder="General" maxLength={80} /></div>
        <div className="field"><label htmlFor="g-desc">Description (optional)</label><textarea id="g-desc" className="input" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What is this group working on?" maxLength={1000} /></div>
        <button className="btn btn-primary btn-block" onClick={createGroup} disabled={busy}>{busy ? 'Creating…' : 'Create group'}</button>
      </Modal>

      <Modal open={modal === 'join'} onClose={() => setModal(null)} title="Join a study group">
        <div className="field"><label htmlFor="g-code">Invite code</label><input id="g-code" className="input" value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder="e.g. AB12CD34" maxLength={16} style={{ letterSpacing: '.12em', fontWeight: 800 }} /></div>
        <button className="btn btn-primary btn-block" onClick={joinGroup} disabled={busy}>{busy ? 'Joining…' : 'Join group'}</button>
      </Modal>
    </div>
  )
}

export function GroupDetail() {
  const { id } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [group, setGroup] = useState<any | null>(null)
  const [myCourses, setMyCourses] = useState<any[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [modal, setModal] = useState<'share' | 'challenge' | 'note' | null>(null)
  const [copied, setCopied] = useState(false)
  const [noteTitle, setNoteTitle] = useState('')
  const [noteContent, setNoteContent] = useState('')
  const [chTitle, setChTitle] = useState('')
  const [chDesc, setChDesc] = useState('')
  const [chType, setChType] = useState('lessons')
  const [chCount, setChCount] = useState(3)
  const [chDue, setChDue] = useState('')

  const load = useCallback(() => {
    if (!id) return
    setError('')
    api(`/api/groups/${id}`).then(setGroup).catch((e) => setError(errMsg(e)))
  }, [id])
  useEffect(() => { load() }, [load])

  if (error && !group) return <div><Link to="/groups" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Groups</Link><ErrorNote message={error} onRetry={load} /></div>
  if (!group) return <Loading label="Opening group…" />

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(group.invite_code)
      setCopied(true); setTimeout(() => setCopied(false), 2000)
    } catch {
      toast(`Invite code: ${group.invite_code}`, 'info')
    }
  }

  const rotate = async () => {
    if (!confirm('Create a new invite code? The old code stops working.')) return
    setBusy('rotate')
    try {
      const res = await api(`/api/groups/${id}/rotate-invite`, { method: 'POST' })
      toast(`New invite code: ${res.invite_code}`); load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const leave = async () => {
    if (group.can_manage) {
      if (!confirm(`Delete group "${group.name}" for everyone? Shared links are removed.`)) return
      setBusy('leave')
      try { await api(`/api/groups/${id}`, { method: 'DELETE' }); toast('Group deleted.'); nav('/groups') } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
    } else {
      if (!confirm(`Leave "${group.name}"?`)) return
      setBusy('leave')
      try { await api(`/api/groups/${id}/leave`, { method: 'POST' }); toast('You left the group.'); nav('/groups') } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
    }
  }

  const openShare = () => {
    setModal('share'); setMyCourses([])
    api('/api/courses').then((d) => setMyCourses(d.courses.filter((c: any) => c.status === 'draft' || c.status === 'published'))).catch((e) => toast(errMsg(e), 'error'))
  }
  const shareCourse = async (courseId: string) => {
    setBusy('share')
    try {
      await api(`/api/groups/${id}/courses`, { method: 'POST', body: { course_id: courseId } })
      toast('Course shared with the group.'); setModal(null); load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }
  const unshare = async (shareId: string) => {
    if (!confirm('Remove this course from the group?')) return
    try { await api(`/api/groups/${id}/courses/${shareId}`, { method: 'DELETE' }); toast('Course removed from the group.'); load() } catch (e) { toast(errMsg(e), 'error') }
  }

  const addNote = async () => {
    if (!noteTitle.trim()) return toast('Add a title for the note.', 'error')
    setBusy('note')
    try {
      await api(`/api/groups/${id}/notes`, { method: 'POST', body: { title: noteTitle.trim(), content: noteContent } })
      toast('Note shared with the group.'); setNoteTitle(''); setNoteContent(''); setModal(null); load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }
  const deleteNote = async (nid: string) => {
    if (!confirm('Delete this group note?')) return
    try { await api(`/api/groups/${id}/notes/${nid}`, { method: 'DELETE' }); load() } catch (e) { toast(errMsg(e), 'error') }
  }

  const addChallenge = async () => {
    if (chTitle.trim().length < 2) return toast('Give the challenge a title.', 'error')
    setBusy('challenge')
    try {
      await api(`/api/groups/${id}/challenges`, { method: 'POST', body: { title: chTitle.trim(), description: chDesc.trim(), target_type: chType, target_count: chCount, due_date: chDue || null } })
      toast('Challenge started!'); setChTitle(''); setChDesc(''); setChDue(''); setModal(null); load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }
  const deleteChallenge = async (cid: string) => {
    if (!confirm('Delete this challenge?')) return
    try { await api(`/api/groups/${id}/challenges/${cid}`, { method: 'DELETE' }); load() } catch (e) { toast(errMsg(e), 'error') }
  }

  const ranked = [...group.members].sort((a: any, b: any) => (b.minutes_this_week || 0) - (a.minutes_this_week || 0))
  const TYPE_LABEL: Record<string, string> = { minutes: 'study minutes', lessons: 'lessons', cards: 'flashcard reviews', quizzes: 'quizzes' }

  return (
    <div className="stack">
      <div className="row-between">
        <Link to="/groups" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Groups</Link>
        <button className="btn btn-danger btn-sm" onClick={leave} disabled={busy === 'leave'}>
          {group.can_manage ? <><Trash2 size={15} /> Delete group</> : <><LogOut size={15} /> Leave group</>}
        </button>
      </div>

      <section className="card">
        <div className="row-between" style={{ alignItems: 'flex-start' }}>
          <div>
            <div className="row" style={{ marginBottom: '.3rem' }}>
              <span className="badge badge-curated">{group.subject}</span>
              <span className="badge badge-soft">{group.member_count} member{group.member_count === 1 ? '' : 's'}</span>
              <span className="badge badge-hybrid"><Flame size={12} /> {group.group_streak} day group streak</span>
              <span className="badge badge-soft">Owner: {group.owner_name}</span>
            </div>
            <h1 style={{ fontSize: '1.8rem', marginBottom: '.2rem' }}>{group.name}</h1>
            {group.description && <p className="muted" style={{ margin: 0 }}>{group.description}</p>}
          </div>
          <div className="card card-pad-sm" style={{ textAlign: 'center' }}>
            <small className="muted" style={{ fontWeight: 700, display: 'block', marginBottom: '.25rem' }}>Invite code</small>
            <div className="row" style={{ justifyContent: 'center' }}>
              <span className="invite-code">{group.invite_code}</span>
              <button className="icon-btn" onClick={copyCode} title="Copy invite code" aria-label="Copy invite code">{copied ? <Check size={16} /> : <Copy size={16} />}</button>
            </div>
            {group.can_manage && <button className="btn btn-ghost btn-sm" onClick={rotate} disabled={busy === 'rotate'}><RefreshCw size={13} /> New code</button>}
          </div>
        </div>
      </section>

      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <div className="stack">
          <div className="card">
            <div className="row-between"><h3 style={{ margin: 0 }}>Shared courses</h3><button className="btn btn-primary btn-sm" onClick={openShare}><Share2 size={15} /> Share a course</button></div>
            {group.shared_courses.length === 0 ? <p className="muted" style={{ margin: '.6rem 0 0' }}>No courses shared yet. Share a course from your library so the group can learn from it.</p> : (
              <div className="stack-sm" style={{ marginTop: '.6rem' }}>
                {group.shared_courses.map((s: any) => (
                  <div key={s.share_id} className="lesson-row" style={{ marginBottom: 0 }}>
                    <CourseCover emoji={s.course.emoji} color={s.course.cover_color} title={s.course.title} size="sm" />
                    <Link to={`/courses/${s.course.id}`} className="grow" style={{ color: 'inherit', textDecoration: 'none' }}>
                      <strong>{s.course.title}</strong>
                      <small>Shared by {s.shared_by_name} · {timeAgo(s.shared_at)} · {s.course.total_lessons} lessons</small>
                    </Link>
                    {s.can_unshare && <button className="icon-btn" title="Remove from group" onClick={() => unshare(s.share_id)} style={{ color: '#b96858' }}><Trash2 size={15} /></button>}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card">
            <div className="row-between"><h3 style={{ margin: 0 }}><Target size={17} style={{ verticalAlign: '-3px' }} /> Challenges</h3><button className="btn btn-outline btn-sm" onClick={() => setModal('challenge')}><Plus size={15} /> New challenge</button></div>
            {group.challenges.length === 0 ? <p className="muted" style={{ margin: '.6rem 0 0' }}>No challenges yet. Start one — minutes, lessons, cards or quizzes count automatically from real study activity.</p> : (
              <div style={{ marginTop: '.7rem' }}>
                {group.challenges.map((ch: any) => (
                  <div key={ch.id} className="challenge-card">
                    <div className="row-between">
                      <div><strong>{ch.title}</strong>{ch.description && <div className="muted" style={{ fontSize: '.84rem' }}>{ch.description}</div>}</div>
                      {ch.can_delete && <button className="icon-btn" onClick={() => deleteChallenge(ch.id)} aria-label="Delete challenge" style={{ color: '#b96858', width: 28, height: 28, fontSize: '.8rem' }}><Trash2 size={14} /></button>}
                    </div>
                    <div className="muted" style={{ fontSize: '.8rem', marginTop: '.2rem' }}>
                      Goal: {ch.target_count} {TYPE_LABEL[ch.target_type] || ch.target_type} · started by {ch.created_by_name}{ch.due_date ? ` · due ${ch.due_date}` : ''}
                    </div>
                    {ch.my_completed && <span className="badge badge-ok" style={{ marginTop: '.35rem' }}><Check size={12} /> You completed this challenge</span>}
                    <div style={{ marginTop: '.45rem' }}>
                      {[...ch.participants].sort((a: any, b: any) => b.progress - a.progress).map((p: any) => (
                        <div key={p.user_id} className="mini-bar">
                          <span style={{ minWidth: 86, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.name}{p.user_id === group.members.find((m: any) => m.user_id === p.user_id)?.user_id && p.name === group.members.find((m: any) => m.name === p.name)?.name ? '' : ''}</span>
                          <ProgressBar percent={p.percent} tone={p.completed ? 'olive' : 'gold'} />
                          <span style={{ minWidth: 62, textAlign: 'right' }}>{p.progress}/{ch.target_count}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="card">
            <div className="row-between"><h3 style={{ margin: 0 }}>Shared notes</h3><button className="btn btn-outline btn-sm" onClick={() => setModal('note')}><Plus size={15} /> Add note</button></div>
            {group.notes.length === 0 ? <p className="muted" style={{ margin: '.6rem 0 0' }}>No group notes yet. Share a summary, a question or a study plan.</p> : (
              <div style={{ marginTop: '.5rem' }}>
                {group.notes.map((n: any) => (
                  <div key={n.id} className="list-item" style={{ alignItems: 'flex-start' }}>
                    <div className="grow">
                      <strong>{n.title}</strong>
                      {n.content && <div style={{ whiteSpace: 'pre-wrap', fontSize: '.9rem', marginTop: '.15rem' }}>{n.content}</div>}
                      <small className="muted">{n.author_name} · {timeAgo(n.updated_at)}</small>
                    </div>
                    {n.can_delete && <button className="icon-btn" onClick={() => deleteNote(n.id)} aria-label="Delete note" style={{ color: '#b96858', width: 28, height: 28, fontSize: '.8rem' }}><Trash2 size={14} /></button>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="stack">
          <div className="card">
            <h3>This week's leaderboard</h3>
            <p className="muted" style={{ fontSize: '.82rem', marginBottom: '.5rem' }}>Real study minutes since Monday. Days with any activity keep the group streak alive.</p>
            {ranked.map((m: any, i: number) => (
              <div key={m.user_id} className="member-row">
                <span className={`rank ${i === 0 ? 'first' : ''}`}>{i + 1}</span>
                <div className="avatar" style={{ width: 34, height: 34, fontSize: '.85rem' }}>{m.avatar_url ? <img src={m.avatar_url} alt="" /> : (m.name || 'L').slice(0, 1).toUpperCase()}</div>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <strong style={{ display: 'block', fontSize: '.9rem' }}>{m.name}{m.role === 'owner' ? ' 👑' : ''}</strong>
                  <small className="muted">{fmtMinutes(m.minutes_this_week)} · {m.lessons_this_week} lessons · {m.cards_this_week} cards · 🔥 {m.streak}</small>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <Modal open={modal === 'share'} onClose={() => setModal(null)} title="Share a course with the group">
        {myCourses.length === 0 ? <p className="muted">You have no courses to share yet. Create one from your material first.</p> : (
          <div className="stack-sm">
            <p className="muted" style={{ fontSize: '.86rem' }}>Members can open the course, its lessons and shared practice material. Only you can edit it.</p>
            {myCourses.map((c) => (
              <button key={c.id} className="lesson-row" style={{ width: '100%', cursor: 'pointer', textAlign: 'left', font: 'inherit', marginBottom: 0 }} onClick={() => shareCourse(c.id)} disabled={busy === 'share'}>
                <CourseCover emoji={c.emoji} color={c.cover_color} title={c.title} size="sm" />
                <span className="grow"><strong>{c.title}</strong><small>{c.total_lessons} lessons · {c.status}</small></span>
                {busy === 'share' ? <span className="spinner spinner-sm" /> : <Share2 size={16} />}
              </button>
            ))}
          </div>
        )}
      </Modal>

      <Modal open={modal === 'challenge'} onClose={() => setModal(null)} title="Start a challenge">
        <div className="field"><label htmlFor="ch-title">Title</label><input id="ch-title" className="input" value={chTitle} onChange={(e) => setChTitle(e.target.value)} placeholder="e.g. Finish 3 lessons this week" maxLength={240} /></div>
        <div className="field"><label htmlFor="ch-desc">Description (optional)</label><input id="ch-desc" className="input" value={chDesc} onChange={(e) => setChDesc(e.target.value)} placeholder="Details for the group" /></div>
        <div className="grid grid-2">
          <div className="field">
            <label htmlFor="ch-type">What counts</label>
            <select id="ch-type" className="input" value={chType} onChange={(e) => setChType(e.target.value)}>
              <option value="lessons">Lessons completed</option>
              <option value="minutes">Study minutes</option>
              <option value="cards">Flashcard reviews</option>
              <option value="quizzes">Quizzes taken</option>
            </select>
          </div>
          <div className="field"><label htmlFor="ch-count">Target</label><input id="ch-count" className="input" type="number" min={1} max={10000} value={chCount} onChange={(e) => setChCount(Math.max(1, Number(e.target.value) || 1))} /></div>
        </div>
        <div className="field"><label htmlFor="ch-due">Due date (optional)</label><input id="ch-due" className="input" type="date" value={chDue} onChange={(e) => setChDue(e.target.value)} /></div>
        <p className="muted" style={{ fontSize: '.84rem' }}>Progress counts each member's real activity after the challenge starts.</p>
        <button className="btn btn-primary btn-block" onClick={addChallenge} disabled={busy === 'challenge'}>{busy === 'challenge' ? 'Starting…' : 'Start challenge'}</button>
      </Modal>

      <Modal open={modal === 'note'} onClose={() => setModal(null)} title="Add a group note">
        <div className="field"><label htmlFor="gn-title">Title</label><input id="gn-title" className="input" value={noteTitle} onChange={(e) => setNoteTitle(e.target.value)} placeholder="e.g. Exam checklist" maxLength={300} /></div>
        <div className="field"><label htmlFor="gn-content">Note</label><textarea id="gn-content" className="input" style={{ minHeight: 150 }} value={noteContent} onChange={(e) => setNoteContent(e.target.value)} placeholder="Share a summary, question or plan…" /></div>
        <button className="btn btn-primary btn-block" onClick={addNote} disabled={busy === 'note'}>{busy === 'note' ? 'Sharing…' : 'Share note'}</button>
      </Modal>
    </div>
  )
}
