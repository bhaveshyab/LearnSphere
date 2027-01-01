import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, ArrowRight, Bookmark, BookOpen, Check, CheckCircle2, ChevronLeft, ChevronRight, Download, Layers, Mic, MicOff, Pause, Play, RefreshCw, Sparkles, Square, Trash2, Volume2,
} from 'lucide-react'
import { api, download, errMsg, LANGUAGES, MODE_LABEL, langName } from '../api'
import { offline } from '../offline'
import { listen, speak, speechSupported, sttSupported, stopSpeaking, isSpeaking } from '../speech'
import { CitationChips, ErrorNote, Loading, ModeBadge, Modal, useToast } from '../ui'

function answerText(q: any): string {
  const a = q?.answer || {}
  if (q?.type === 'mcq') return typeof a.answer === 'string' ? a.answer : (q.options?.[a.answer_index] ?? '')
  if (q?.type === 'true_false') return a.answer ? 'True' : 'False'
  if (a.reference) return a.reference
  return a.answer || ''
}

export default function Lesson() {
  const { id } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [lesson, setLesson] = useState<any | null>(null)
  const [course, setCourse] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [offlineFlag, setOfflineFlag] = useState(false)
  const [audioStatus, setAudioStatus] = useState<any | null>(null)
  const [speaking, setSpeaking] = useState(false)
  const [mp3Url, setMp3Url] = useState('')
  const [audioBusy, setAudioBusy] = useState('')
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [answer, setAnswer] = useState<any | null>(null)
  const [listening, setListening] = useState(false)
  const stopListenRef = useRef<(() => void) | null>(null)
  const [activeSpeak, setActiveSpeak] = useState('')
  const [bookmarkOpen, setBookmarkOpen] = useState<number | null>(null)
  const [bookmarkLabel, setBookmarkLabel] = useState('')
  const [noteTitle, setNoteTitle] = useState('')
  const [noteContent, setNoteContent] = useState('')
  const [noteBusy, setNoteBusy] = useState(false)
  const [revealed, setRevealed] = useState<Record<number, boolean>>({})
  const [reflection, setReflection] = useState('')
  const [actionBusy, setActionBusy] = useState(false)
  const [regenOpen, setRegenOpen] = useState(false)
  const [regenText, setRegenText] = useState('')
  const [regenMode, setRegenMode] = useState('auto')
  const [regenBusy, setRegenBusy] = useState(false)
  const [translateLang, setTranslateLang] = useState('')
  const [translateBusy, setTranslateBusy] = useState(false)
  const [toolBusy, setToolBusy] = useState('')
  const [marking, setMarking] = useState(false)
  const startedRef = useRef(Date.now())
  const audioElRef = useRef<HTMLAudioElement | null>(null)
  const finishedRef = useRef(false)

  const load = useCallback(async () => {
    if (!id) return
    try {
      const data = await api(`/api/lessons/${id}`)
      setLesson(data)
      setOfflineFlag(false)
      offline.saveLesson(data).catch(() => undefined)
      api(`/api/courses/${data.course_id}`).then((c) => { setCourse(c); offline.saveCourse(c).catch(() => undefined) }).catch(() => undefined)
    } catch (e) {
      const cached = await offline.getLesson(id).catch(() => null)
      if (cached) {
        setLesson(cached); setOfflineFlag(true)
        const c = await offline.getCourse(cached.course_id).catch(() => null)
        if (c) setCourse(c)
      } else {
        setError(errMsg(e))
      }
    }
  }, [id])

  useEffect(() => {
    startedRef.current = Date.now()
    setAnswer(null); setMp3Url(''); setRevealed({}); setReflection('')
    load()
    api('/api/audio/status', { auth: false }).then(setAudioStatus).catch(() => undefined)
    return () => {
      stopSpeaking()
      stopListenRef.current?.()
    }
  }, [load])

  const content = lesson?.content || {}
  const script = useMemo(() => {
    if (!lesson) return ''
    const c = lesson.content || {}
    const parts: string[] = [lesson.title]
    if (c.introduction?.text) parts.push(c.introduction.text)
    for (const b of c.explanation || []) if (b?.text) parts.push(b.text)
    if (c.key_concepts?.length) { parts.push('Key concepts.'); for (const k of c.key_concepts) parts.push(`${k.term}. ${k.definition}`) }
    if (c.takeaways?.length) { parts.push('Important takeaways.'); for (const b of c.takeaways) if (b?.text) parts.push(b.text) }
    return parts.join('\n\n')
  }, [lesson])

  if (error && !lesson) return <div><Link to="/library" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Library</Link><ErrorNote message={error} onRetry={load} /></div>
  if (!lesson) return <Loading label="Opening lesson…" />

  const lc = lesson.course || {}
  const progress = lesson.progress || {}
  const completed = progress.status === 'completed'
  const allLessons: any[] = course?.lessons || []

  const toggleNarration = () => {
    if (speaking) {
      stopSpeaking(); setSpeaking(false); return
    }
    setSpeaking(true)
    speak(script.slice(0, 8000), lesson.language || 'en', {
      onEnd: () => setSpeaking(false),
      onError: (msg) => { setSpeaking(false); toast(msg, 'error') },
    })
  }

  const generateMp3 = async () => {
    setAudioBusy('mp3')
    try {
      const asset = await api(`/api/audio/lessons/${lesson.id}`, { method: 'POST', body: { language: lesson.language || 'en' } })
      setMp3Url(`/api/audio/assets/${asset.id}/file?token=${encodeURIComponent(localStorage.getItem('learnsphere_token') || '')}`)
      toast('MP3 ready. Use the player below to listen or download it.')
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setAudioBusy('') }
  }

  const ask = async (text?: string) => {
    const q = (text ?? question).trim()
    if (!q) return
    setQuestion(q)
    setAsking(true)
    setAnswer(null)
    try {
      const res = await api('/api/tutor/quick', { method: 'POST', body: { lesson_id: lesson.id, question: q, mode: 'standard' } })
      setAnswer({ ...res, question: q })
    } catch (e) { toast(errMsg(e), 'error') } finally { setAsking(false) }
  }

  const startVoice = () => {
    if (listening) {
      stopListenRef.current?.(); setListening(false); return
    }
    const stop = listen(
      (text) => { setListening(false); setQuestion(text); ask(text) },
      (msg) => { setListening(false); toast(msg, 'error') },
      lesson.language || 'en',
    )
    if (stop) { stopListenRef.current = stop; setListening(true) }
  }

  const speakText = (key: string, text: string) => {
    if (activeSpeak === key) { stopSpeaking(); setActiveSpeak(''); return }
    setActiveSpeak(key)
    speak(text.slice(0, 4000), lesson.language || 'en', {
      onEnd: () => setActiveSpeak(''),
      onError: (msg) => { setActiveSpeak(''); toast(msg, 'error') },
    })
  }

  const markComplete = async () => {
    setMarking(true)
    const secs = Math.max(5, Math.min(300, Math.round((Date.now() - startedRef.current) / 1000)))
    try {
      await api(`/api/progress/lessons/${lesson.id}`, { method: 'POST', body: { completed: true, seconds_delta: secs } })
      finishedRef.current = true
      toast('Lesson marked complete!')
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setMarking(false) }
  }

  const saveBookmark = async (idx: number) => {
    try {
      await api(`/api/lessons/${lesson.id}/bookmarks`, { method: 'POST', body: { sentence_index: idx, label: bookmarkLabel.trim() || (content.explanation?.[idx]?.text || '').slice(0, 80) } })
      toast('Bookmark saved.')
      setBookmarkOpen(null); setBookmarkLabel('')
      load()
    } catch (e) { toast(errMsg(e), 'error') }
  }
  const removeBookmark = async (bid: string) => {
    try { await api(`/api/bookmarks/${bid}`, { method: 'DELETE' }); load() } catch (e) { toast(errMsg(e), 'error') }
  }

  const addNote = async () => {
    if (!noteTitle.trim() && !noteContent.trim()) return toast('Add a title or some text for your note.', 'error')
    setNoteBusy(true)
    try {
      await api('/api/notes', { method: 'POST', body: { title: noteTitle.trim() || 'Lesson note', content: noteContent.trim(), lesson_id: lesson.id, course_id: lesson.course_id } })
      setNoteTitle(''); setNoteContent('')
      toast('Note saved.')
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setNoteBusy(false) }
  }
  const deleteNote = async (nid: string) => {
    if (!confirm('Delete this note?')) return
    try { await api(`/api/notes/${nid}`, { method: 'DELETE' }); load() } catch (e) { toast(errMsg(e), 'error') }
  }

  const completeAction = async () => {
    if (!lesson.action?.id) return
    setActionBusy(true)
    try {
      await api(`/api/actions/${lesson.action.id}/complete`, { method: 'POST', body: { reflection: reflection.trim() } })
      toast('Practical action saved!')
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setActionBusy(false) }
  }

  const regenerate = async () => {
    setRegenBusy(true)
    try {
      await api(`/api/lessons/${lesson.id}/regenerate`, { method: 'POST', body: { instructions: regenText.trim(), mode: regenMode } })
      toast('Lesson rebuilt.')
      setRegenOpen(false); setRegenText('')
      await load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setRegenBusy(false) }
  }

  const translate = async () => {
    if (!translateLang || translateLang === lesson.language) return toast('Choose a different language first.', 'error')
    setTranslateBusy(true)
    try {
      await api(`/api/lessons/${lesson.id}/translate`, { method: 'POST', body: { language: translateLang } })
      toast(`Lesson translated into ${langName(translateLang)}.`)
      await load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setTranslateBusy(false) }
  }

  const lessonQuiz = async () => {
    if (lesson.quiz_id) return nav(`/quiz/${lesson.quiz_id}`)
    setToolBusy('quiz')
    try {
      const res = await api('/api/quizzes/generate', { method: 'POST', body: { lesson_id: lesson.id, count: 5, mode: 'auto' } })
      nav(`/quiz/${res.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setToolBusy('') }
  }
  const lessonDeck = async () => {
    setToolBusy('deck')
    try {
      const res = await api('/api/decks/generate', { method: 'POST', body: { lesson_id: lesson.id, count: 8, mode: 'auto' } })
      toast('Flashcards created from this lesson.')
      nav(`/flashcards?deck=${res.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setToolBusy('') }
  }
  const exportLesson = async (fmt: 'md' | 'pdf') => {
    if (fmt === 'pdf') {
      // PDF export is available for whole courses. Send the user to the course page for the PDF.
      return nav(`/courses/${lesson.course_id}`)
    }
    setToolBusy('export')
    try {
      await download(`/api/exports/lesson/${lesson.id}?format=md`, `${lesson.title}.md`)
      toast('Lesson downloaded.')
    } catch (e) { toast(errMsg(e), 'error') } finally { setToolBusy('') }
  }

  return (
    <div>
      <div className="row-between" style={{ marginBottom: '.8rem' }}>
        <Link to={`/courses/${lesson.course_id}`} className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> {lc.title || 'Course'}</Link>
        <div className="row">
          {offlineFlag && <span className="offline-flag">Offline copy · showing saved data</span>}
          <span className="badge badge-soft">{lesson.position_in_course || lesson.position + 1} of {lesson.total_lessons || allLessons.length || '—'}</span>
          <ModeBadge mode={lesson.mode} note={lesson.generation_note} />
        </div>
      </div>

      <div className="lesson-layout">
        <article className="lesson-main">
          <h1 style={{ marginBottom: '.3rem' }}>{lesson.title}</h1>
          {lesson.summary && <p className="muted" style={{ fontSize: '1.02rem' }}>{lesson.summary}</p>}
          <div className="row" style={{ marginBottom: '1rem' }}>
            <span className="badge badge-soft">{langName(lesson.language)}</span>
            <span className="badge badge-soft">{lesson.estimated_minutes} min</span>
            {completed ? <span className="badge badge-ok"><CheckCircle2 size={13} /> Completed</span> : progress.status === 'in_progress' ? <span className="badge badge-hybrid">In progress</span> : null}
          </div>

          {lesson.generation_note && <div className="notice notice-olive" style={{ marginBottom: '1.1rem' }}><strong>How this lesson was made:</strong> {lesson.generation_note}</div>}
          {offlineFlag && <div className="notice" style={{ marginBottom: '1.1rem' }}>You are viewing a saved offline copy. Progress, notes and tutor answers need a connection.</div>}

          <div className="lesson-body">
            {content.introduction?.text && (
              <div className="lesson-block">
                <p style={{ fontSize: '1.1rem', fontWeight: 600 }}>{content.introduction.text}<CitationChips citations={content.introduction.citations} /></p>
              </div>
            )}

            {content.objectives?.length > 0 && (
              <section>
                <h2>What you will learn</h2>
                <ul className="obj-list">{content.objectives.map((o: string, i: number) => <li key={i}>{o}</li>)}</ul>
              </section>
            )}

            {(content.explanation || []).length > 0 && (
              <section>
                <h2>Explanation</h2>
                {(content.explanation || []).map((b: any, i: number) => (
                  <div key={i} className="lesson-block">
                    <p>{b.text}<CitationChips citations={b.citations} /></p>
                    <div className="row" style={{ gap: '.3rem' }}>
                      <button className="btn btn-ghost btn-sm" onClick={() => speakText('exp-' + i, b.text)} title="Read this paragraph aloud">
                        {activeSpeak === 'exp-' + i ? <Square size={13} /> : <Volume2 size={13} />} {activeSpeak === 'exp-' + i ? 'Stop' : 'Listen'}
                      </button>
                      <button className="btn btn-ghost btn-sm" onClick={() => { setBookmarkOpen(i); setBookmarkLabel('') }}><Bookmark size={13} /> Bookmark</button>
                    </div>
                  </div>
                ))}
              </section>
            )}

            {(content.key_concepts || []).length > 0 && (
              <section>
                <h2>Key concepts</h2>
                {(content.key_concepts || []).map((k: any, i: number) => (
                  <div key={i} className="concept-card">
                    <strong>{k.term}</strong>
                    <span>{k.definition}<CitationChips citations={k.citations} /></span>
                  </div>
                ))}
              </section>
            )}

            {(content.examples || []).length > 0 && (
              <section>
                <h2>Examples</h2>
                {(content.examples || []).map((b: any, i: number) => (
                  <div key={i} className="concept-card" style={{ background: '#FBF6EE' }}>
                    <span>{b.text}<CitationChips citations={b.citations} /></span>
                  </div>
                ))}
              </section>
            )}

            {content.applications?.text && (
              <section>
                <h2>Try it yourself {content.applications.supplementary && <span className="sup-note">suggested task, not from the source</span>}</h2>
                <div className="action-card">
                  <p style={{ margin: 0 }}>{content.applications.text}<CitationChips citations={content.applications.citations} /></p>
                </div>
              </section>
            )}

            {(content.takeaways || []).length > 0 && (
              <section>
                <h2>Key takeaways</h2>
                <ul className="take-list">
                  {(content.takeaways || []).map((b: any, i: number) => (
                    <li key={i}>{b.text}<CitationChips citations={b.citations} /></li>
                  ))}
                </ul>
              </section>
            )}

            {(content.gaps || []).length > 0 && (
              <div className="gap-note">
                <strong>Not covered by your source:</strong>
                <ul style={{ margin: '.3rem 0 0', paddingLeft: '1.2rem' }}>{(content.gaps || []).map((g: string, i: number) => <li key={i}>{g}</li>)}</ul>
              </div>
            )}

            {(content.supplementary_notes || []).length > 0 && (
              <div className="gap-note" style={{ background: 'rgba(120,145,108,.14)' }}>
                <strong>Notes about this lesson:</strong>
                <ul style={{ margin: '.3rem 0 0', paddingLeft: '1.2rem' }}>{(content.supplementary_notes || []).map((g: string, i: number) => <li key={i}>{g}</li>)}</ul>
              </div>
            )}

            {(content.practice || []).length > 0 && (
              <section>
                <h2>Check your understanding</h2>
                {(content.practice || []).map((p: any, i: number) => (
                  <div key={i} className="concept-card">
                    <div className="row" style={{ marginBottom: '.3rem' }}><span className="badge badge-soft">{p.type?.replace('_', ' ')}</span></div>
                    <p style={{ fontWeight: 700, marginBottom: '.4rem', whiteSpace: 'pre-wrap' }}>{p.prompt}</p>
                    {p.options?.length > 0 && p.type === 'mcq' && (
                      <ul style={{ margin: '0 0 .4rem', paddingLeft: '1.1rem', fontSize: '.92rem' }}>{p.options.map((o: string, oi: number) => <li key={oi}>{o}</li>)}</ul>
                    )}
                    <button className="btn btn-outline btn-sm" onClick={() => setRevealed((r) => ({ ...r, [i]: !r[i] }))}>{revealed[i] ? 'Hide answer' : 'Show answer'}</button>
                    {revealed[i] && (
                      <div className="feedback ok" style={{ marginTop: '.5rem' }}>
                        <strong>Answer:</strong> {answerText(p)}
                        {p.explanation && <div style={{ marginTop: '.3rem' }}><strong>Why:</strong> {p.explanation}</div>}
                      </div>
                    )}
                  </div>
                ))}
                <button className="btn btn-outline btn-sm" onClick={lessonQuiz} disabled={toolBusy === 'quiz'}><Sparkles size={15} /> {lesson.quiz_id ? 'Open scored quiz' : toolBusy === 'quiz' ? 'Building quiz…' : 'Turn this lesson into a scored quiz'}</button>
              </section>
            )}

            {lesson.action && (
              <section>
                <h2>Practical action</h2>
                <div className="action-card">
                  <strong style={{ display: 'block', fontSize: '1.05rem' }}>{lesson.action.title}</strong>
                  <p className="muted" style={{ margin: '.25rem 0 .7rem' }}>{lesson.action.description}</p>
                  {lesson.action.completed ? (
                    <div className="form-success" style={{ marginBottom: 0 }}>
                      <Check size={15} style={{ verticalAlign: '-2px' }} /> Completed. {lesson.action.reflection ? `Your reflection: “${lesson.action.reflection}”` : ''}
                    </div>
                  ) : (
                    <>
                      <div className="field"><label htmlFor="lc-reflect">Reflection (optional)</label><textarea id="lc-reflect" className="input" style={{ minHeight: 70 }} value={reflection} onChange={(e) => setReflection(e.target.value)} placeholder="What did you try? What did you notice?" /></div>
                      <button className="btn btn-olive" onClick={completeAction} disabled={actionBusy}><CheckCircle2 size={16} /> {actionBusy ? 'Saving…' : 'Mark as done'}</button>
                    </>
                  )}
                </div>
              </section>
            )}
          </div>

          <div className="footer-nav">
            {lesson.prev_lesson ? <Link to={`/lessons/${lesson.prev_lesson.id}`} className="btn btn-outline"><ChevronLeft size={16} /> Previous</Link> : <span />}
            <button className="btn btn-primary" onClick={markComplete} disabled={marking || offlineFlag}>{completed ? <><Check size={16} /> Completed</> : marking ? 'Saving…' : <><CheckCircle2 size={16} /> Mark complete</>}</button>
            {lesson.next_lesson && <Link to={`/lessons/${lesson.next_lesson.id}`} className="btn btn-accent">Next lesson <ChevronRight size={16} /></Link>}
          </div>
        </article>

        <aside className="lesson-aside">
          <div className="card">
            <h3><Volume2 size={17} style={{ verticalAlign: '-3px' }} /> Listen to this lesson</h3>
            {speechSupported() ? (
              <button className="btn btn-primary btn-block" onClick={toggleNarration}>
                {speaking ? <><Pause size={16} /> Pause narration</> : <><Play size={16} /> Play narration</>}
              </button>
            ) : (
              <p className="notice">This browser does not support speech narration. Try Chrome, Edge or Safari.</p>
            )}
            <p className="muted" style={{ fontSize: '.8rem', margin: '.5rem 0 .6rem' }}>
              {audioStatus?.server_generation
                ? 'Browser narration is active. You can also create a downloadable MP3.'
                : 'Browser narration is active. Downloadable MP3 needs TTS_PROVIDER=edge on the server.'}
            </p>
            {audioStatus?.server_generation && (
              <button className="btn btn-outline btn-block btn-sm" onClick={generateMp3} disabled={audioBusy === 'mp3'}><Download size={15} /> {audioBusy === 'mp3' ? 'Creating MP3…' : 'Create downloadable MP3'}</button>
            )}
            {mp3Url && (
              <div className="stack-sm" style={{ marginTop: '.6rem' }}>
                <audio ref={audioElRef} controls src={mp3Url} style={{ width: '100%' }} />
                <a className="btn btn-ghost btn-sm" href={mp3Url} download={`${lesson.title}.mp3`}><Download size={14} /> Download MP3</a>
              </div>
            )}
            {(lesson.audio_assets || []).length > 0 && (
              <div style={{ marginTop: '.6rem' }}>
                <small className="muted">Saved MP3s:</small>
                {lesson.audio_assets.map((a: any) => (
                  <button key={a.id} className="btn btn-ghost btn-sm btn-block" onClick={() => setMp3Url(`/api/audio/assets/${a.id}/file?token=${encodeURIComponent(localStorage.getItem('learnsphere_token') || '')}`)}>
                    <Play size={13} /> {langName(a.language)} · {a.voice}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="card">
            <h3><Mic size={17} style={{ verticalAlign: '-3px' }} /> Ask Lumi about this lesson</h3>
            <div className="field">
              <label htmlFor="ask-q" className="sr-only">Your question</label>
              <textarea id="ask-q" className="input" style={{ minHeight: 66 }} value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="e.g. Why is oxygen released?" />
            </div>
            <div className="row">
              <button className="btn btn-outline btn-sm" onClick={startVoice} disabled={!sttSupported() && !listening} title={sttSupported() ? 'Ask by voice' : 'Voice input is not supported in this browser'}>
                {listening ? <MicOff size={15} /> : <Mic size={15} />} {listening ? 'Stop listening' : 'Voice'}
              </button>
              <button className="btn btn-primary btn-sm" onClick={() => ask()} disabled={asking || !question.trim()}>{asking ? 'Thinking…' : 'Ask'}</button>
            </div>
            {!sttSupported() && <small className="muted">Voice input needs Chrome or Edge. You can still type your question.</small>}
            {asking && <div className="loading-block" style={{ minHeight: 80, padding: '1rem 0' }}><span className="spinner spinner-sm" /><small>Lumi is looking in your material…</small></div>}
            {answer && (
              <div className="stack-sm" style={{ marginTop: '.7rem' }}>
                <div className="row-between">
                  <span className={`badge ${answer.mode === 'ai' ? 'badge-ai' : answer.mode === 'ai_general' ? 'badge-hybrid' : 'badge-extractive'}`}>
                    {answer.mode === 'ai' ? 'AI answer · sources used' : answer.mode === 'ai_general' ? 'AI answer · general knowledge' : 'Extractive · passages shown instead of an AI answer'}
                  </span>
                  <button className="btn btn-ghost btn-sm" onClick={() => speakText('answer', answer.content)}>{activeSpeak === 'answer' ? <Square size={13} /> : <Volume2 size={13} />} {activeSpeak === 'answer' ? 'Stop' : 'Read aloud'}</button>
                </div>
                <div style={{ whiteSpace: 'pre-wrap', fontSize: '.93rem', background: 'var(--bg)', borderRadius: 12, padding: '.7rem .8rem' }}>{answer.content}</div>
                {answer.citations?.length > 0 && <CitationChips citations={answer.citations} />}
                {answer.notice && <div className="notice" style={{ fontSize: '.82rem' }}>{answer.notice}</div>}
              </div>
            )}
          </div>

          <div className="card">
            <h3>Lesson tools</h3>
            <div className="stack-sm">
              <button className="btn btn-outline btn-sm" onClick={() => setRegenOpen(true)}><RefreshCw size={15} /> Regenerate lesson</button>
              <div className="input-row">
                <select className="input" value={translateLang} onChange={(e) => setTranslateLang(e.target.value)} aria-label="Translate lesson to">
                  <option value="">Translate to…</option>
                  {LANGUAGES.filter((l) => l.code !== lesson.language).map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
                </select>
                <button className="btn btn-outline btn-sm" onClick={translate} disabled={translateBusy || !translateLang}>{translateBusy ? 'Translating…' : 'Go'}</button>
              </div>
              <small className="muted">Translation needs Ollama. It keeps the original source quotes.</small>
              <button className="btn btn-outline btn-sm" onClick={lessonDeck} disabled={toolBusy === 'deck'}><Layers size={15} /> {toolBusy === 'deck' ? 'Building deck…' : 'Make flashcards from this lesson'}</button>
              <button className="btn btn-outline btn-sm" onClick={() => exportLesson('md')} disabled={toolBusy === 'export'}><Download size={15} /> Download lesson (Markdown)</button>
              <Link to={`/courses/${lesson.course_id}`} className="btn btn-outline btn-sm"><Download size={15} /> PDF export on the course page</Link>
              <button className="btn btn-ghost btn-sm" onClick={() => { offline.saveLesson(lesson).then(() => toast('Saved on this device for offline reading.')).catch((e) => toast(errMsg(e), 'error')) }}><Download size={15} /> Save offline copy</button>
            </div>
          </div>

          {lesson.bookmarks?.length > 0 && (
            <div className="card">
              <h3><Bookmark size={16} style={{ verticalAlign: '-2px' }} /> Bookmarks</h3>
              {lesson.bookmarks.map((b: any) => (
                <div key={b.id} className="list-item">
                  <div className="grow"><strong style={{ fontSize: '.86rem' }}>{b.label || `Paragraph ${b.sentence_index + 1}`}</strong></div>
                  <button className="icon-btn" style={{ width: 28, height: 28, fontSize: '.8rem' }} onClick={() => removeBookmark(b.id)} aria-label="Remove bookmark"><Trash2 size={14} /></button>
                </div>
              ))}
            </div>
          )}

          <div className="card">
            <h3>Your notes on this lesson</h3>
            <div className="field"><input className="input" value={noteTitle} onChange={(e) => setNoteTitle(e.target.value)} placeholder="Note title" maxLength={300} aria-label="Note title" /></div>
            <div className="field"><textarea className="input" style={{ minHeight: 70 }} value={noteContent} onChange={(e) => setNoteContent(e.target.value)} placeholder="Write what you want to remember…" aria-label="Note text" /></div>
            <button className="btn btn-primary btn-sm btn-block" onClick={addNote} disabled={noteBusy}>{noteBusy ? 'Saving…' : 'Save note'}</button>
            {(lesson.notes || []).length > 0 && (
              <div style={{ marginTop: '.7rem' }}>
                {lesson.notes.map((n: any) => (
                  <div key={n.id} className="list-item">
                    <div className="grow"><strong style={{ fontSize: '.88rem' }}>{n.title}</strong><div className="muted" style={{ fontSize: '.82rem', whiteSpace: 'pre-wrap' }}>{n.content}</div></div>
                    <button className="icon-btn" style={{ width: 28, height: 28, fontSize: '.8rem' }} onClick={() => deleteNote(n.id)} aria-label="Delete note"><Trash2 size={14} /></button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {allLessons.length > 0 && (
            <div className="card">
              <h3><BookOpen size={16} style={{ verticalAlign: '-2px' }} /> Course contents</h3>
              {allLessons.map((l: any) => (
                <Link key={l.id} to={`/lessons/${l.id}`} className={`toc-row ${l.id === lesson.id ? 'active' : ''} ${l.progress?.status === 'completed' ? 'done' : ''}`}>
                  {l.progress?.status === 'completed' ? <CheckCircle2 size={14} /> : <span>{l.position + 1}.</span>}
                  <span className="clamp-2">{l.title}</span>
                </Link>
              ))}
            </div>
          )}
        </aside>
      </div>

      <Modal open={bookmarkOpen !== null} onClose={() => setBookmarkOpen(null)} title="Add bookmark">
        {bookmarkOpen !== null && <p className="muted" style={{ fontSize: '.88rem' }}>Paragraph {bookmarkOpen + 1}: “{(content.explanation?.[bookmarkOpen]?.text || '').slice(0, 160)}…”</p>}
        <div className="field"><label htmlFor="bm-label">Label (optional)</label><input id="bm-label" className="input" value={bookmarkLabel} onChange={(e) => setBookmarkLabel(e.target.value)} placeholder="e.g. Exam definition" maxLength={300} /></div>
        <button className="btn btn-primary btn-block" onClick={() => bookmarkOpen !== null && saveBookmark(bookmarkOpen)}>Save bookmark</button>
      </Modal>

      <Modal open={regenOpen} onClose={() => setRegenOpen(false)} title="Regenerate this lesson">
        <div className="field"><label htmlFor="rg-instr">Instructions for Lumi (optional)</label><textarea id="rg-instr" className="input" value={regenText} onChange={(e) => setRegenText(e.target.value)} placeholder="e.g. Simplify the explanation and add a real-world analogy" maxLength={1500} /></div>
        <div className="field">
          <label htmlFor="rg-mode">Mode</label>
          <select id="rg-mode" className="input" value={regenMode} onChange={(e) => setRegenMode(e.target.value)}>
            <option value="auto">Auto — Ollama when available, else extractive</option>
            <option value="ollama">Ollama only — fail clearly if not ready</option>
            <option value="extractive">Extractive only — no LLM</option>
          </select>
        </div>
        <p className="muted" style={{ fontSize: '.84rem' }}>Regenerating replaces this lesson's explanation, practice and flashcards. Your progress and notes stay.</p>
        <button className="btn btn-primary btn-block" onClick={regenerate} disabled={regenBusy}>{regenBusy ? 'Rebuilding…' : 'Regenerate lesson'}</button>
      </Modal>
    </div>
  )
}
