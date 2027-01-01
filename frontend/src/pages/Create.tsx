import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, BookOpen, CheckCircle2, FileText, Sparkles } from 'lucide-react'
import { api, errMsg, LANGUAGES } from '../api'
import { EmptyState, ErrorNote, Loading, Lumi, useToast } from '../ui'

export default function Create() {
  const [params] = useSearchParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [docs, setDocs] = useState<any[] | null>(null)
  const [error, setError] = useState('')
  const preset = (params.get('docs') || '').split(',').filter(Boolean)
  const [selected, setSelected] = useState<string[]>(preset)
  const [title, setTitle] = useState('')
  const [objective, setObjective] = useState('')
  const [difficulty, setDifficulty] = useState('beginner')
  const [language, setLanguage] = useState('en')
  const [duration, setDuration] = useState(10)
  const [chapters, setChapters] = useState(3)
  const [perChapter, setPerChapter] = useState(2)
  const [format, setFormat] = useState('interactive')
  const [depth, setDepth] = useState('balanced')
  const [mode, setMode] = useState('auto')
  const [system, setSystem] = useState<any | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api('/api/documents').then((d) => {
      const ready = d.documents.filter((x: any) => x.status === 'ready')
      setDocs(ready)
      setSelected((prev) => { const valid = prev.filter((id) => ready.some((r: any) => r.id === id)); return valid.length ? valid : ready.slice(0, 1).map((r: any) => r.id) })
    }).catch((e) => setError(errMsg(e)))
    api('/api/system/status', { auth: false }).then(setSystem).catch(() => undefined)
  }, [])

  const toggle = (id: string) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))

  const submit = async () => {
    setError('')
    if (!selected.length) return setError('Choose at least one ready document.')
    setBusy(true)
    try {
      const res = await api('/api/courses/generate', {
        method: 'POST',
        body: {
          document_ids: selected, title: title.trim(), objective: objective.trim(), difficulty, language,
          lesson_duration: duration, chapter_count: chapters, lessons_per_chapter: perChapter,
          learning_format: format, explanation_depth: depth, mode,
        },
      })
      toast('Course generation started.')
      nav(`/courses/${res.id}`)
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setBusy(false)
    }
  }

  const ai = system?.ai
  const aiReady = !!(ai?.reachable && ai?.model_available)

  return (
    <div>
      <div className="page-head">
        <div>
          <Link to="/library" className="btn btn-ghost btn-sm" style={{ marginBottom: '.3rem' }}><ArrowLeft size={16} /> Library</Link>
          <h1>Create a course</h1>
          <p>Choose your source material and how you want the course to look. Every lesson will cite your sources.</p>
        </div>
      </div>

      {error && <ErrorNote message={error} />}

      {docs === null ? <Loading label="Loading your materials…" /> : docs.length === 0 ? (
        <EmptyState icon={<FileText size={40} />} title="No ready material yet" text="Add and process a PDF, notes or a link first, then come back to build a course."
          action={<Link to="/library" className="btn btn-primary">Go to Library</Link>} />
      ) : (
        <div className="grid grid-2" style={{ alignItems: 'start' }}>
          <div className="stack">
            <div className="card">
              <h3>1 · Source material</h3>
              <p className="muted" style={{ fontSize: '.88rem' }}>Select one or more ready documents. All of them become evidence for the course.</p>
              <div className="stack-sm">
                {docs.map((d) => (
                  <label key={d.id} className="check" style={{ padding: '.55rem .7rem', borderRadius: 12, background: selected.includes(d.id) ? '#EFE4D4' : 'var(--bg)', justifyContent: 'flex-start', alignItems: 'flex-start' }}>
                    <input type="checkbox" checked={selected.includes(d.id)} onChange={() => toggle(d.id)} style={{ marginTop: 3 }} />
                    <span>
                      <strong style={{ display: 'block', fontSize: '.92rem' }}>{d.title}</strong>
                      <small className="muted">{d.file_type} · {d.chunk_count} passages{d.page_count ? ` · ${d.page_count} pages` : ''}</small>
                    </span>
                  </label>
                ))}
              </div>
            </div>

            <div className="card">
              <h3>2 · Shape the course</h3>
              <div className="field">
                <label htmlFor="c-title">Course title (optional)</label>
                <input id="c-title" className="input" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Leave empty and LearnSphere will name it from your source" maxLength={280} />
              </div>
              <div className="field">
                <label htmlFor="c-objective">Your learning objective (optional)</label>
                <textarea id="c-objective" className="input" style={{ minHeight: 70 }} value={objective} onChange={(e) => setObjective(e.target.value)} placeholder="e.g. Explain photosynthesis for my biology exam" maxLength={1000} />
              </div>
              <div className="grid grid-2">
                <div className="field">
                  <label htmlFor="c-level">Difficulty</label>
                  <select id="c-level" className="input" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
                    <option value="beginner">Beginner</option>
                    <option value="intermediate">Intermediate</option>
                    <option value="advanced">Advanced</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="c-lang">Lesson language</label>
                  <select id="c-lang" className="input" value={language} onChange={(e) => setLanguage(e.target.value)}>
                    {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="c-format">Learning format</label>
                  <select id="c-format" className="input" value={format} onChange={(e) => setFormat(e.target.value)}>
                    <option value="interactive">Interactive (practice in lessons)</option>
                    <option value="reading">Reading focused</option>
                    <option value="listening">Listening focused</option>
                    <option value="mixed">Mixed</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="c-depth">Explanation depth</label>
                  <select id="c-depth" className="input" value={depth} onChange={(e) => setDepth(e.target.value)}>
                    <option value="concise">Concise</option>
                    <option value="balanced">Balanced</option>
                    <option value="deep">Deep</option>
                  </select>
                </div>
              </div>
              <div className="grid grid-3">
                <div className="field">
                  <label htmlFor="c-chapters">Chapters</label>
                  <select id="c-chapters" className="input" value={chapters} onChange={(e) => setChapters(Number(e.target.value))}>
                    {[1, 2, 3, 4, 5, 6].map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="c-per">Lessons per chapter</label>
                  <select id="c-per" className="input" value={perChapter} onChange={(e) => setPerChapter(Number(e.target.value))}>
                    {[1, 2, 3].map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="c-duration">Minutes per lesson</label>
                  <select id="c-duration" className="input" value={duration} onChange={(e) => setDuration(Number(e.target.value))}>
                    {[3, 5, 10, 15, 20, 30].map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                </div>
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label htmlFor="c-mode">How should lessons be written?</label>
                <select id="c-mode" className="input" value={mode} onChange={(e) => setMode(e.target.value)}>
                  <option value="auto">Auto — use Ollama when it is ready, else the local extractive builder</option>
                  <option value="ollama">Ollama only — fail clearly if the model is not ready</option>
                  <option value="extractive">Extractive only — no LLM, assemble lessons from source passages</option>
                </select>
                <small>
                  {aiReady ? `Ollama is ready with ${ai?.model}.` : ai ? `Ollama is not ready: ${ai.message}` : 'Checking Ollama status…'}
                  {' '}Extractive mode is always labelled and never pretends to be AI.
                </small>
              </div>
            </div>
          </div>

          <div className="stack" style={{ position: 'sticky', top: '1rem' }}>
            <div className="card" style={{ textAlign: 'center' }}>
              <Lumi size={110} mood="cheer" />
              <h3>Ready when you are</h3>
              <p className="muted" style={{ fontSize: '.9rem' }}>
                {selected.length} source{selected.length === 1 ? '' : 's'} · {chapters} chapter{chapters === 1 ? '' : 's'} · {chapters * perChapter} lesson{chapters * perChapter === 1 ? '' : 's'} · about {duration * chapters * perChapter} min
              </p>
              <button className="btn btn-primary btn-lg btn-block" onClick={submit} disabled={busy || !selected.length}>
                {busy ? 'Starting…' : <><Sparkles size={18} /> Generate my course</>}
              </button>
              <p className="muted" style={{ fontSize: '.8rem', margin: '.7rem 0 0' }}>
                {mode !== 'extractive' && aiReady ? 'This can take a few minutes with a local model. You can watch progress on the next page.' : 'This usually finishes in seconds with the extractive builder.'}
              </p>
            </div>
            <div className="card card-pad-sm">
              <div className="row"><CheckCircle2 size={16} color="#78916C" /><small>Every citation is checked against a real passage from your material.</small></div>
              <div className="row" style={{ marginTop: '.4rem' }}><CheckCircle2 size={16} color="#78916C" /><small>New courses start as a private draft. You choose if and when to publish.</small></div>
              <div className="row" style={{ marginTop: '.4rem' }}><CheckCircle2 size={16} color="#78916C" /><small>Generation runs in the background. You can leave this page and come back.</small></div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
