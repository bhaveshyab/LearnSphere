import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, ArrowRight, Check } from 'lucide-react'
import { api, errMsg, LANGUAGES } from '../api'
import { useAuth } from '../auth'
import { Lumi } from '../ui'

const INTERESTS = ['Biology', 'Mathematics', 'Physics', 'Chemistry', 'History', 'Computer science', 'Economics', 'Psychology', 'Literature', 'Study skills', 'Languages', 'Business', 'Medicine', 'Environment']
const GOALS = ['Pass my exam', 'Understand my study material', 'Learn a new skill', 'Prepare for a course', 'Improve my grades', 'Personal curiosity']
const STYLES = [
  { id: 'interactive', label: 'Interactive', text: 'Quizzes and practice as I go' },
  { id: 'reading', label: 'Reading', text: 'Clear written lessons first' },
  { id: 'listening', label: 'Listening', text: 'Audio and narration help me' },
  { id: 'mixed', label: 'Mixed', text: 'A bit of everything' },
]
const LEVELS = [
  { id: 'beginner', label: 'Beginner', text: 'New to this subject' },
  { id: 'intermediate', label: 'Intermediate', text: 'I know the basics' },
  { id: 'advanced', label: 'Advanced', text: 'I want depth and nuance' },
]

export default function Onboarding() {
  const { profile, user, refresh, preferences } = useAuth()
  const nav = useNavigate()
  const [step, setStep] = useState(0)
  const [interests, setInterests] = useState<string[]>(profile?.interests || [])
  const [customInterest, setCustomInterest] = useState('')
  const [goals, setGoals] = useState<string[]>(profile?.learning_goals || [])
  const [goalText, setGoalText] = useState('')
  const [style, setStyle] = useState(profile?.learning_style || 'interactive')
  const [level, setLevel] = useState(profile?.knowledge_level || 'beginner')
  const [daily, setDaily] = useState(profile?.daily_goal_minutes || 20)
  const [learningLang, setLearningLang] = useState(profile?.learning_language || 'en')
  const [uiLang, setUiLang] = useState(profile?.ui_language || 'en')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const toggle = (list: string[], setList: (v: string[]) => void, value: string, max: number) => {
    if (list.includes(value)) setList(list.filter((x) => x !== value))
    else if (list.length < max) setList([...list, value])
  }
  const addCustom = () => {
    const v = customInterest.trim()
    if (!v) return
    if (!interests.some((i) => i.toLowerCase() === v.toLowerCase()) && interests.length < 12) setInterests([...interests, v])
    setCustomInterest('')
  }
  const finish = async () => {
    setError('')
    setBusy(true)
    try {
      await api('/api/users/onboarding', {
        method: 'POST',
        body: {
          interests, learning_goals: goals.length ? goals : ['Understand my study material'],
          learning_language: learningLang, ui_language: uiLang, audio_language: learningLang,
          learning_style: style, knowledge_level: level, daily_goal_minutes: daily,
        },
      })
      await refresh()
      nav('/home', { replace: true })
    } catch (e) {
      setError(errMsg(e))
    } finally {
      setBusy(false)
    }
  }

  const steps = [
    {
      title: `Welcome${user?.name ? `, ${user.name.split(' ')[0]}` : ''}! What do you want to learn?`,
      text: 'Pick a few subjects. Lumi uses them to recommend Discover courses and to shape your lessons.',
      body: (
        <>
          <div className="pill-group" style={{ marginBottom: '.9rem' }}>
            {INTERESTS.map((i) => (
              <button key={i} type="button" className={`pill ${interests.includes(i) ? 'active' : ''}`} onClick={() => toggle(interests, setInterests, i, 12)}>{i}</button>
            ))}
          </div>
          <div className="input-row">
            <input className="input" value={customInterest} onChange={(e) => setCustomInterest(e.target.value)} placeholder="Add your own subject…" maxLength={60}
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addCustom() } }} />
            <button type="button" className="btn btn-outline" onClick={addCustom}>Add</button>
          </div>
          <p className="muted" style={{ marginTop: '.4rem' }}>{interests.length ? `Selected: ${interests.join(', ')}` : 'You can skip this and add interests later.'}</p>
        </>
      ),
    },
    {
      title: 'What is your goal right now?',
      text: 'Choose one or more. You can add your own.',
      body: (
        <>
          <div className="pill-group" style={{ marginBottom: '.9rem' }}>
            {GOALS.map((g) => (
              <button key={g} type="button" className={`pill ${goals.includes(g) ? 'active' : ''}`} onClick={() => toggle(goals, setGoals, g, 6)}>{g}</button>
            ))}
          </div>
          <div className="input-row">
            <input className="input" value={goalText} onChange={(e) => setGoalText(e.target.value)} placeholder="Or write your own goal…" maxLength={120}
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); const v = goalText.trim(); if (v && !goals.includes(v) && goals.length < 6) setGoals([...goals, v]); setGoalText('') } }} />
            <button type="button" className="btn btn-outline" onClick={() => { const v = goalText.trim(); if (v && !goals.includes(v) && goals.length < 6) setGoals([...goals, v]); setGoalText('') }}>Add</button>
          </div>
          {goals.filter((g) => !GOALS.includes(g)).length > 0 && (
            <div className="pill-group" style={{ marginTop: '.8rem' }}>
              {goals.filter((g) => !GOALS.includes(g)).map((g) => (
                <button key={g} type="button" className="pill active" onClick={() => toggle(goals, setGoals, g, 6)}>{g} ×</button>
              ))}
            </div>
          )}
        </>
      ),
    },
    {
      title: 'How do you learn best?',
      text: 'This sets the default lesson format and explanation depth.',
      body: (
        <>
          <div className="grid grid-2" style={{ marginBottom: '1.1rem' }}>
            {STYLES.map((s) => (
              <button key={s.id} type="button" className={`card card-pad-sm ${style === s.id ? 'selected-card' : ''}`} style={{ textAlign: 'left', cursor: 'pointer', borderColor: style === s.id ? '#6F4E37' : undefined, borderWidth: 2 }} onClick={() => setStyle(s.id)}>
                <strong>{s.label}</strong>
                <div className="muted" style={{ fontSize: '.84rem' }}>{s.text}</div>
              </button>
            ))}
          </div>
          <h3 style={{ fontSize: '1rem' }}>Your current level</h3>
          <div className="pill-group">
            {LEVELS.map((l) => (
              <button key={l.id} type="button" className={`pill ${level === l.id ? 'active' : ''}`} onClick={() => setLevel(l.id)} title={l.text}>{l.label}</button>
            ))}
          </div>
        </>
      ),
    },
    {
      title: 'Set your daily goal and language',
      text: 'A small daily goal is easier to keep. You can change it any time in Profile.',
      body: (
        <>
          <div className="field">
            <label htmlFor="ob-daily">Daily study goal: <strong>{daily} minutes</strong></label>
            <input id="ob-daily" type="range" min={5} max={120} step={5} value={daily} onChange={(e) => setDaily(Number(e.target.value))} style={{ accentColor: '#6F4E37' }} />
            <div className="pill-group" style={{ marginTop: '.3rem' }}>
              {[10, 20, 30, 45, 60].map((m) => (
                <button key={m} type="button" className={`pill ${daily === m ? 'active' : ''}`} onClick={() => setDaily(m)}>{m} min</button>
              ))}
            </div>
          </div>
          <div className="grid grid-2">
            <div className="field">
              <label htmlFor="ob-learn-lang">I want to learn in</label>
              <select id="ob-learn-lang" className="input" value={learningLang} onChange={(e) => setLearningLang(e.target.value)}>
                {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="ob-ui-lang">App language</label>
              <select id="ob-ui-lang" className="input" value={uiLang} onChange={(e) => setUiLang(e.target.value)}>
                {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
              </select>
              <small>Lessons, audio and tutor support English, Tamil, Hindi and German. The interface text is in English for now.</small>
            </div>
          </div>
        </>
      ),
    },
  ]

  const s = steps[step]
  const last = step === steps.length - 1

  return (
    <div className="onboarding-wrap">
      <div className="onboarding-card">
        <div className="row-between" style={{ marginBottom: '.8rem' }}>
          <div className="row"><Lumi size={54} mood={last ? 'cheer' : 'happy'} /><strong style={{ fontSize: '1.05rem' }}>Let's set up your learning</strong></div>
          <span className="muted" style={{ fontWeight: 700, fontSize: '.84rem' }}>Step {step + 1} of {steps.length}</span>
        </div>
        <div className="steps">{steps.map((_, i) => <span key={i} className={i < step ? 'done' : i === step ? 'current' : ''} />)}</div>
        <h1 style={{ fontSize: '1.55rem', marginBottom: '.3rem' }}>{s.title}</h1>
        <p className="muted" style={{ marginBottom: '1.1rem' }}>{s.text}</p>
        {error && <div className="form-error" role="alert">{error}</div>}
        {s.body}
        <div className="row-between" style={{ marginTop: '1.4rem' }}>
          {step > 0 ? (
            <button className="btn btn-ghost" onClick={() => setStep(step - 1)}><ArrowLeft size={17} /> Back</button>
          ) : <span />}
          {last ? (
            <button className="btn btn-primary btn-lg" onClick={finish} disabled={busy}>{busy ? 'Saving…' : <>Start learning <Check size={18} /></>}</button>
          ) : (
            <button className="btn btn-primary" onClick={() => setStep(step + 1)}>Next <ArrowRight size={17} /></button>
          )}
        </div>
        {!last && (
          <button className="btn btn-ghost btn-sm btn-block" style={{ marginTop: '.6rem' }} onClick={finish} disabled={busy}>Skip setup and use defaults</button>
        )}
      </div>
    </div>
  )
}
