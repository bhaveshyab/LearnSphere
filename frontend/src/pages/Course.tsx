import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, BookOpen, CheckCircle2, ChevronRight, Download, FileText, Globe2, Layers, Pencil, Share2, Sparkles, Trash2, Users,
} from 'lucide-react'
import { api, download, errMsg, MODE_LABEL, langName } from '../api'
import { offline } from '../offline'
import { CourseCover, EmptyState, ErrorNote, Loading, Modal, ModeBadge, ProgressBar, fmtMinutes, useToast } from '../ui'

export default function Course() {
  const { id } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [course, setCourse] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [modal, setModal] = useState<'edit' | 'share' | 'notion' | null>(null)
  const [editTitle, setEditTitle] = useState('')
  const [editDesc, setEditDesc] = useState('')
  const [groups, setGroups] = useState<any[] | null>(null)
  const [notionStatus, setNotionStatus] = useState<any | null>(null)
  const [notionToken, setNotionToken] = useState('')
  const [notionPage, setNotionPage] = useState('')
  const [notionRemember, setNotionRemember] = useState(true)
  const pollRef = useRef<number | null>(null)

  const load = useCallback(async () => {
    if (!id) return
    try {
      const data = await api(`/api/courses/${id}`)
      setCourse(data)
      offline.saveCourse(data).catch(() => undefined)
    } catch (e) {
      // Offline fallback: show the saved copy if one exists.
      const cached = await offline.getCourse(id).catch(() => null)
      if (cached) {
        setCourse({ ...cached, _offline: true })
      } else {
        setError(errMsg(e))
      }
    }
  }, [id])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (course?.status !== 'generating') return
    pollRef.current = window.setInterval(load, 1600)
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
  }, [course?.status, load])

  if (error && !course) return <div><Link to="/library" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Library</Link><ErrorNote message={error} onRetry={load} /></div>
  if (!course) return <Loading label="Opening course…" />

  const canEdit = !!course.can_edit && !course._offline
  const doneIds = new Set((course.lessons || []).filter((l: any) => l.progress?.status === 'completed').map((l: any) => l.id))

  const patch = async (body: any, okMsg: string) => {
    setBusy('patch')
    try {
      await api(`/api/courses/${id}`, { method: 'PATCH', body })
      toast(okMsg)
      await load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const saveEdit = async () => {
    if (!editTitle.trim()) return toast('Title cannot be empty.', 'error')
    await patch({ title: editTitle.trim(), description: editDesc.trim() }, 'Course updated.')
    setModal(null)
  }

  const removeCourse = async () => {
    if (!confirm(`Delete "${course.title}"? Lessons, quiz and flashcards for this course will be removed. Your source documents stay.`)) return
    setBusy('delete')
    try {
      await api(`/api/courses/${id}`, { method: 'DELETE' })
      offline.removeCourse(id!).catch(() => undefined)
      toast('Course deleted.')
      nav('/library')
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const exportCourse = async (fmt: string, name: string) => {
    setBusy('export-' + fmt)
    try {
      await download(`/api/exports/course/${id}?format=${fmt}`, name)
      toast(`Downloaded ${name}.`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const openQuiz = async () => {
    if (course.quiz_id) return nav(`/quiz/${course.quiz_id}`)
    setBusy('quiz')
    try {
      const res = await api('/api/quizzes/generate', { method: 'POST', body: { course_id: id, count: 6, mode: 'auto' } })
      toast('Quiz created from the lessons.')
      nav(`/quiz/${res.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const openDeck = async () => {
    if (course.deck_id) return nav(`/flashcards?deck=${course.deck_id}`)
    setBusy('deck')
    try {
      const res = await api('/api/decks/generate', { method: 'POST', body: { course_id: id, count: 10, mode: 'auto' } })
      toast('Flashcard deck created from the lessons.')
      nav(`/flashcards?deck=${res.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const openShare = async () => {
    setModal('share')
    setGroups(null)
    api('/api/groups').then((d) => setGroups(d.groups)).catch((e) => { setGroups([]); toast(errMsg(e), 'error') })
  }
  const shareTo = async (gid: string, name: string) => {
    setBusy('share')
    try {
      await api(`/api/groups/${gid}/courses`, { method: 'POST', body: { course_id: id } })
      toast(`Shared with ${name}.`)
      setModal(null)
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }

  const openNotion = async () => {
    setModal('notion')
    try {
      const s = await api('/api/exports/notion/status')
      setNotionStatus(s)
      if (s.connected) setNotionPage(s.parent_page_id || '')
    } catch { setNotionStatus({ connected: false }) }
  }
  const sendNotion = async () => {
    if (notionToken.trim().length < 10 && !(notionStatus?.connected && notionToken.trim())) return toast('Paste your Notion integration token.', 'error')
    if (notionPage.trim().length < 10) return toast('Paste the Notion parent page link or id.', 'error')
    setBusy('notion')
    try {
      let token = notionToken.trim()
      if (!token && notionStatus?.connected) {
        // The server can only reuse a saved token with a new endpoint-free flow: ask for it again.
        return toast('Paste your Notion token again to confirm the export.', 'error')
      }
      const res = await api('/api/exports/notion', { method: 'POST', body: { course_id: id, token, parent_page_id: notionPage.trim(), remember: notionRemember } })
      toast(`Exported ${res.blocks} blocks to Notion.`)
      setModal(null); setNotionToken('')
      if (res.url) window.open(res.url, '_blank', 'noopener')
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy('') }
  }
  const disconnectNotion = async () => {
    try { await api('/api/exports/notion', { method: 'DELETE' }); setNotionStatus({ connected: false }); toast('Notion connection removed.') } catch (e) { toast(errMsg(e), 'error') }
  }

  const statusBadge = () => {
    if (course.status === 'generating') return <span className="badge badge-hybrid">Generating {course.progress}%</span>
    if (course.status === 'failed') return <span className="badge badge-warn">Generation failed</span>
    if (course.is_public) return <span className="badge badge-ok">Public</span>
    if (course.status === 'published') return <span className="badge badge-soft">Published</span>
    return <span className="badge badge-soft">Private draft</span>
  }

  return (
    <div className="stack">
      <div className="row-between">
        <Link to="/library" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Library</Link>
        {course._offline && <span className="offline-flag">Offline copy · showing saved data</span>}
      </div>

      {course.status === 'generating' && (
        <div className="card">
          <div className="row"><span className="spinner spinner-sm" /><strong>Building your course… {course.progress}%</strong></div>
          <div style={{ marginTop: '.6rem' }}><ProgressBar percent={course.progress || 0} tone="gold" /></div>
          <p className="muted" style={{ margin: '.5rem 0 0' }}>The app is planning chapters, writing lessons and checking citations. This page updates on its own.</p>
        </div>
      )}
      {course.status === 'failed' && (
        <div className="notice notice-clay">
          <strong>Course generation failed.</strong> {course.generation_error || 'Unknown error.'} Create a new course from the same material, or keep it for reference.
        </div>
      )}

      <section className="course-hero" style={{ background: `linear-gradient(135deg, ${course.cover_color || '#6F4E37'} 0%, #4b3224 115%)` }}>
        <div className="emoji-box">{course.emoji || '📘'}</div>
        <div>
          {course.origin_course_id && <div className="rec-eyebrow" style={{ color: '#F3D9B5' }}>Saved from Discover</div>}
          <h1>{course.title}</h1>
          {course.description && <p>{course.description}</p>}
          <div className="row" style={{ marginTop: '.6rem' }}>
            <ModeBadge mode={course.mode} />
            <span className="badge" style={{ background: 'rgba(255,255,255,.2)', color: '#FFFDF8' }}>{statusBadge()}</span>
            <span className="badge" style={{ background: 'rgba(255,255,255,.2)', color: '#FFFDF8' }}>{course.difficulty}</span>
            <span className="badge" style={{ background: 'rgba(255,255,255,.2)', color: '#FFFDF8' }}>{langName(course.language)}</span>
            <span className="badge" style={{ background: 'rgba(255,255,255,.2)', color: '#FFFDF8' }}>{course.total_lessons} lessons · {fmtMinutes(course.estimated_minutes)}</span>
          </div>
        </div>
      </section>

      {course.generation_note && (
        <div className="notice notice-olive"><strong>How this course was made:</strong> {course.generation_note}</div>
      )}

      {course.objectives?.length > 0 && (
        <div className="card">
          <h3>What you will be able to do</h3>
          <ul className="obj-list" style={{ marginBottom: 0 }}>
            {course.objectives.map((o: string, i: number) => <li key={i}>{o}</li>)}
          </ul>
        </div>
      )}

      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <div className="stack">
          {course.chapters?.length > 0 ? course.chapters.map((ch: any, ci: number) => (
            <div key={ch.id} className="card chapter-block">
              <div className="chapter-head">
                <span className="chapter-num">{ci + 1}</span>
                <div style={{ flex: 1, minWidth: 160 }}>
                  <h3 style={{ margin: 0 }}>{ch.title}</h3>
                  {ch.summary && <p className="muted" style={{ margin: '.15rem 0 0', fontSize: '.88rem' }}>{ch.summary}</p>}
                </div>
              </div>
              {ch.lessons.length === 0 && <p className="muted" style={{ margin: 0 }}>No lessons in this chapter yet.</p>}
              {ch.lessons.map((l: any) => (
                <Link key={l.id} to={`/lessons/${l.id}`} className={`lesson-row ${doneIds.has(l.id) ? 'done' : ''}`}>
                  <span className="lesson-state">{doneIds.has(l.id) ? <CheckCircle2 size={18} /> : l.position + 1}</span>
                  <span className="grow">
                    <strong>{l.title}</strong>
                    <small>{l.estimated_minutes} min{l.position === course.lessons.length - 1 ? '' : ''} · {doneIds.has(l.id) ? 'Completed' : l.progress?.status === 'in_progress' ? `In progress (${l.progress.progress_percent}%)` : 'Not started'}{l.mode ? ` · ${MODE_LABEL[l.mode] || l.mode}` : ''}</small>
                  </span>
                  <ChevronRight size={18} color="#887565" />
                </Link>
              ))}
            </div>
          )) : course.unassigned_lessons?.length > 0 && (
            <div className="card">
              {course.unassigned_lessons.map((l: any) => (
                <Link key={l.id} to={`/lessons/${l.id}`} className="lesson-row">
                  <span className="lesson-state">{doneIds.has(l.id) ? <CheckCircle2 size={18} /> : l.position + 1}</span>
                  <span className="grow"><strong>{l.title}</strong><small>{l.estimated_minutes} min</small></span>
                  <ChevronRight size={18} color="#887565" />
                </Link>
              ))}
            </div>
          )}
        </div>

        <div className="stack">
          <div className="card">
            <h3>Progress</h3>
            <ProgressBar percent={course.progress_percent} />
            <p className="muted" style={{ margin: '.5rem 0 .9rem' }}>{course.completed_lessons} of {course.total_lessons} lessons completed</p>
            <div className="stack-sm">
              <button className="btn btn-primary btn-block" onClick={() => {
                const next = (course.lessons || []).find((l: any) => l.progress?.status !== 'completed') || course.lessons?.[0]
                if (next) nav(`/lessons/${next.id}`)
              }} disabled={!course.lessons?.length}><BookOpen size={17} /> {course.completed ? 'Review lessons' : course.completed_lessons > 0 ? 'Continue course' : 'Start first lesson'}</button>
              <button className="btn btn-olive btn-block" onClick={openQuiz} disabled={busy === 'quiz' || !course.lessons?.length}><Sparkles size={17} /> {course.quiz_id ? 'Open course quiz' : busy === 'quiz' ? 'Building quiz…' : 'Build a quiz'}</button>
              <button className="btn btn-outline btn-block" onClick={openDeck} disabled={busy === 'deck' || !course.lessons?.length}><Layers size={17} /> {course.deck_id ? 'Open flashcard deck' : busy === 'deck' ? 'Building deck…' : 'Build flashcards'}</button>
            </div>
          </div>

          {canEdit && (
            <div className="card">
              <h3>Course settings</h3>
              <div className="stack-sm">
                {course.status !== 'generating' && course.status !== 'failed' && (
                  course.status === 'draft' ? (
                    <button className="btn btn-accent btn-block" onClick={() => patch({ status: 'published' }, 'Course published.')} disabled={busy === 'patch'}><Globe2 size={16} /> Publish course</button>
                  ) : (
                    <>
                      <button className="btn btn-outline btn-block" onClick={() => patch({ is_public: !course.is_public }, course.is_public ? 'Removed from public Discover.' : 'Listed publicly in Discover.')} disabled={busy === 'patch'}>
                        <Globe2 size={16} /> {course.is_public ? 'Make private again' : 'List publicly in Discover'}
                      </button>
                      <button className="btn btn-ghost btn-block" onClick={() => patch({ status: 'draft', is_public: false }, 'Moved back to private draft.')} disabled={busy === 'patch'}>Move back to draft</button>
                    </>
                  )
                )}
                <button className="btn btn-outline btn-block" onClick={() => { setEditTitle(course.title); setEditDesc(course.description || ''); setModal('edit') }}><Pencil size={16} /> Edit title and description</button>
                <button className="btn btn-outline btn-block" onClick={openShare}><Users size={16} /> Share with a study group</button>
                <button className="btn btn-danger btn-block" onClick={removeCourse} disabled={busy === 'delete'}><Trash2 size={16} /> Delete course</button>
              </div>
            </div>
          )}

          <div className="card">
            <h3><Download size={17} style={{ verticalAlign: '-3px' }} /> Export &amp; offline</h3>
            <div className="stack-sm">
              <button className="btn btn-outline btn-block" onClick={() => exportCourse('pdf', `${course.title}.pdf`)} disabled={busy === 'export-pdf'}><FileText size={16} /> {busy === 'export-pdf' ? 'Preparing…' : 'PDF document'}</button>
              <button className="btn btn-outline btn-block" onClick={() => exportCourse('md', `${course.title}.md`)} disabled={busy === 'export-md'}><FileText size={16} /> Markdown</button>
              <button className="btn btn-outline btn-block" onClick={() => exportCourse('zip', `${course.title}-obsidian.zip`)} disabled={busy === 'export-zip'}><Download size={16} /> Obsidian vault (ZIP)</button>
              <button className="btn btn-outline btn-block" onClick={() => exportCourse('readwise', `${course.title}-readwise.csv`)} disabled={busy === 'export-readwise'}><Download size={16} /> Readwise highlights (CSV)</button>
              <button className="btn btn-outline btn-block" onClick={() => exportCourse('json', `${course.title}.json`)} disabled={busy === 'export-json'}><Download size={16} /> JSON data</button>
              {canEdit && <button className="btn btn-outline btn-block" onClick={openNotion}><Share2 size={16} /> Send to Notion</button>}
            </div>
            <p className="muted" style={{ fontSize: '.8rem', margin: '.7rem 0 0' }}>This course is saved on this device for offline reading when you open it online. Open each lesson once to keep it offline too.</p>
          </div>

          {canEdit && course.documents?.length > 0 && (
            <div className="card">
              <h3>Source material</h3>
              {course.documents.map((d: any) => (
                <Link key={d.id} to={`/library/${d.id}`} className="list-item" style={{ color: 'inherit', textDecoration: 'none' }}>
                  <div className="doc-icon">{d.file_type?.slice(0, 4)}</div>
                  <div className="grow"><strong>{d.title}</strong><small>{d.status}</small></div>
                  <ChevronRight size={16} />
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>

      <Modal open={modal === 'edit'} onClose={() => setModal(null)} title="Edit course">
        <div className="field"><label htmlFor="ce-title">Title</label><input id="ce-title" className="input" value={editTitle} onChange={(e) => setEditTitle(e.target.value)} maxLength={280} /></div>
        <div className="field"><label htmlFor="ce-desc">Description</label><textarea id="ce-desc" className="input" value={editDesc} onChange={(e) => setEditDesc(e.target.value)} /></div>
        <button className="btn btn-primary btn-block" onClick={saveEdit} disabled={busy === 'patch'}>Save changes</button>
      </Modal>

      <Modal open={modal === 'share'} onClose={() => setModal(null)} title="Share with a study group">
        {groups === null ? <Loading label="Loading your groups…" /> : groups.length === 0 ? (
          <EmptyState icon={<Users size={34} />} title="You are not in a group yet" text="Create or join a study group first, then share this course." action={<Link to="/groups" className="btn btn-primary" onClick={() => setModal(null)}>Go to Groups</Link>} />
        ) : (
          <div className="stack-sm">
            <p className="muted" style={{ fontSize: '.88rem' }}>Members of the group can open this course, its lessons and shared material. They cannot edit it.</p>
            {groups.map((g) => (
              <button key={g.id} className="lesson-row" style={{ width: '100%', cursor: 'pointer', textAlign: 'left', font: 'inherit' }} onClick={() => shareTo(g.id, g.name)} disabled={busy === 'share'}>
                <span className="lesson-state">👥</span>
                <span className="grow"><strong>{g.name}</strong><small>{g.member_count} members · {g.subject}</small></span>
                {busy === 'share' ? <span className="spinner spinner-sm" /> : <Share2 size={16} />}
              </button>
            ))}
          </div>
        )}
      </Modal>

      <Modal open={modal === 'notion'} onClose={() => setModal(null)} title="Send course to Notion">
        <p className="muted" style={{ fontSize: '.88rem' }}>
          Create an integration at notion.so/my-integrations, share your target page with it, then paste the token and page id.
          {notionStatus?.connected && <> The server remembers your last setup ({notionStatus.account_name}), but you must paste the token again for each export.</>}
        </p>
        <div className="field"><label htmlFor="n-token">Notion integration token</label><input id="n-token" className="input" value={notionToken} onChange={(e) => setNotionToken(e.target.value)} placeholder="ntn_… or secret_…" autoComplete="off" /></div>
        <div className="field"><label htmlFor="n-page">Parent page link or id</label><input id="n-page" className="input" value={notionPage} onChange={(e) => setNotionPage(e.target.value)} placeholder="https://www.notion.so/…" /></div>
        <label className="check" style={{ marginBottom: '.9rem' }}><input type="checkbox" checked={notionRemember} onChange={(e) => setNotionRemember(e.target.checked)} /> Remember the token (encrypted on the server)</label>
        <button className="btn btn-primary btn-block" onClick={sendNotion} disabled={busy === 'notion'}>{busy === 'notion' ? 'Exporting…' : 'Export to Notion'}</button>
        {notionStatus?.connected && <button className="btn btn-ghost btn-block btn-sm" style={{ marginTop: '.4rem' }} onClick={disconnectNotion}>Remove saved Notion connection</button>}
      </Modal>
    </div>
  )
}
