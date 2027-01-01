import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, ArrowRight, CheckCircle2, RotateCcw, XCircle } from 'lucide-react'
import { api, errMsg } from '../api'
import { ErrorNote, Loading, ModeBadge, ProgressBar, useToast } from '../ui'

const TYPE_LABEL: Record<string, string> = {
  mcq: 'Multiple choice', true_false: 'True or false', fill_blank: 'Fill in the blank',
  short_answer: 'Short answer', conceptual: 'Concept check', application: 'Application',
}

function isAnswered(v: any): boolean {
  if (v === undefined || v === null) return false
  if (typeof v === 'string') return v.trim().length > 0
  return true
}

export default function Quiz() {
  const { id } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [quiz, setQuiz] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [index, setIndex] = useState(0)
  const [answers, setAnswers] = useState<Record<string, any>>({})
  const [draft, setDraft] = useState('')
  const [checked, setChecked] = useState<Record<string, any>>({})
  const [checking, setChecking] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState<any | null>(null)
  const [retrying, setRetrying] = useState(false)
  const started = useRef(Date.now())

  useEffect(() => {
    api(`/api/quizzes/${id}`).then((q) => { setQuiz(q); started.current = Date.now() }).catch((e) => setError(errMsg(e)))
  }, [id])

  useEffect(() => {
    if (!quiz) return
    const q = quiz.questions[index]
    setDraft(typeof answers[q?.id] === 'string' ? answers[q.id] : '')
  }, [index, quiz])

  const questions: any[] = quiz?.questions || []
  const q = questions[index]
  const answer = q ? answers[q.id] : undefined
  const check = q ? checked[q.id] : undefined
  const isLast = index === questions.length - 1
  const answeredCount = useMemo(() => questions.filter((x) => isAnswered(answers[x.id])).length, [answers, questions])

  if (error) return <div><Link to="/library" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Back</Link><ErrorNote message={error} /></div>
  if (!quiz) return <Loading label="Loading quiz…" />

  const setAnswer = (value: any) => setAnswers((a) => ({ ...a, [q.id]: value }))

  const doCheck = async () => {
    if (!isAnswered(answer)) return
    setChecking(true)
    try {
      const res = await api(`/api/quizzes/${id}/check`, { method: 'POST', body: { question_id: q.id, answer } })
      setChecked((c) => ({ ...c, [q.id]: res }))
    } catch (e) { toast(errMsg(e), 'error') } finally { setChecking(false) }
  }

  const submit = async () => {
    if (answeredCount < questions.length) {
      const ok = confirm(`You have answered ${answeredCount} of ${questions.length} questions. Submit anyway?`)
      if (!ok) return
    }
    setSubmitting(true)
    try {
      const seconds = Math.round((Date.now() - started.current) / 1000)
      const res = await api(`/api/quizzes/${id}/submit`, { method: 'POST', body: { answers, duration_seconds: seconds } })
      setResult(res)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (e) { toast(errMsg(e), 'error') } finally { setSubmitting(false) }
  }

  const retryWrong = async (questionIds: string[]) => {
    if (!questionIds.length) {
      toast('You have no wrong answers to retry. Nice work!')
      return
    }
    setRetrying(true)
    try {
      const res = await api(`/api/quizzes/${id}/retry`, { method: 'POST', body: { question_ids: questionIds } })
      nav(`/quiz/${res.id}`)
    } catch (e) { toast(errMsg(e), 'error') } finally { setRetrying(false) }
  }

  if (result) {
    const pct = Math.round(result.attempt?.percent || 0)
    const wrongIds = (result.details || []).filter((d: any) => !d.correct).map((d: any) => d.question_id)
    return (
      <div className="quiz-wrap stack">
        <div className="card score-hero">
          <div className="rec-eyebrow">{quiz.title}</div>
          <div className="big">{pct}%</div>
          <h3 style={{ marginTop: '.3rem' }}>{pct >= 85 ? 'Excellent work!' : pct >= 60 ? 'Good progress — keep going.' : 'Not quite yet — review and try again.'}</h3>
          <p className="muted">You answered {result.correct_count} of {result.total} correctly.</p>
          <div className="row" style={{ justifyContent: 'center' }}>
            <button className="btn btn-primary" onClick={() => retryWrong(wrongIds)} disabled={retrying || wrongIds.length === 0}><RotateCcw size={16} /> {wrongIds.length ? `Retry ${wrongIds.length} missed` : 'Nothing to retry'}</button>
            {quiz.course_id && <Link to={`/courses/${quiz.course_id}`} className="btn btn-outline">Back to course</Link>}
            <Link to="/flashcards" className="btn btn-outline">Review flashcards</Link>
          </div>
        </div>

        {result.weak_concepts?.length > 0 && (
          <div className="card">
            <h3>Ideas to review</h3>
            <div className="row">{result.weak_concepts.map((c: string) => <span key={c} className="badge badge-warn">{c}</span>)}</div>
          </div>
        )}

        <h2 style={{ marginTop: '.4rem' }}>Review your answers</h2>
        {questions.map((qq: any, i: number) => {
          const d = result.details.find((x: any) => x.question_id === qq.id)
          if (!d) return null
          const given = answers[qq.id]
          return (
            <div key={qq.id} className="card">
              <div className="row-between" style={{ marginBottom: '.3rem' }}>
                <span className="badge badge-soft">Question {i + 1} · {TYPE_LABEL[qq.type] || qq.type}</span>
                {d.correct ? <span className="badge badge-ok"><CheckCircle2 size={13} /> Correct</span> : <span className="badge badge-warn"><XCircle size={13} /> Not yet</span>}
              </div>
              <p style={{ fontWeight: 700, whiteSpace: 'pre-wrap' }}>{qq.prompt}</p>
              {qq.options?.length > 0 && (
                <ul style={{ margin: '0 0 .5rem', paddingLeft: '1.1rem', fontSize: '.92rem' }}>
                  {qq.options.map((o: string, oi: number) => <li key={oi} style={{ fontWeight: qq.type === 'mcq' && oi === given ? 800 : 500 }}>{o}</li>)}
                </ul>
              )}
              <div className="feedback ok" style={{ marginTop: '.4rem' }}>
                <div><strong>Your answer:</strong> {qq.type === 'mcq' && typeof given === 'number' ? qq.options[given] : typeof given === 'boolean' ? (given ? 'True' : 'False') : isAnswered(given) ? String(given) : 'Not answered'}</div>
                <div style={{ marginTop: '.3rem' }}><strong>Correct answer:</strong> {d.correct_answer}</div>
                {d.explanation && <div style={{ marginTop: '.3rem' }}><strong>Why:</strong> {d.explanation}</div>}
                {d.source_label && <div className="muted" style={{ marginTop: '.3rem', fontSize: '.84rem' }}>Source: {d.source_label}{d.source_quote ? ` — “${d.source_quote}”` : ''}</div>}
              </div>
            </div>
          )
        })}
      </div>
    )
  }

  return (
    <div className="quiz-wrap stack">
      <div className="row-between">
        <Link to={quiz.course_id ? `/courses/${quiz.course_id}` : '/home'} className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Leave quiz</Link>
        <div className="row"><ModeBadge mode={quiz.mode} /><span className="badge badge-soft">{quiz.difficulty}</span></div>
      </div>
      <div>
        <h1 style={{ fontSize: '1.5rem', marginBottom: '.2rem' }}>{quiz.title}</h1>
        <p className="muted" style={{ margin: 0 }}>{questions.length} questions · answers are checked against your source material</p>
      </div>

      <div className="quiz-progress">
        <span className="badge badge-soft">Question {index + 1} of {questions.length}</span>
        <div style={{ flex: 1 }}><ProgressBar percent={(answeredCount / questions.length) * 100} /></div>
      </div>

      {q && (
        <div className="card">
          <div className="row" style={{ marginBottom: '.5rem' }}>
            <span className="badge badge-hybrid">{TYPE_LABEL[q.type] || q.type}</span>
            {q.concept && <span className="badge badge-soft">Concept: {q.concept}</span>}
          </div>
          <p style={{ fontSize: '1.1rem', fontWeight: 700, whiteSpace: 'pre-wrap', lineHeight: 1.55 }}>{q.prompt}</p>
          {q.source_label && !check && <p className="muted" style={{ fontSize: '.8rem' }}>Source: {q.source_label}</p>}

          {q.type === 'mcq' && q.options.map((opt: string, oi: number) => {
            let cls = 'option-btn'
            if (check) {
              const correctIdx = q.options.indexOf(check.correct_answer)
              if (oi === correctIdx) cls += ' correct'
              else if (oi === answer) cls += ' wrong'
            } else if (answer === oi) cls += ' selected'
            return (
              <button key={oi} className={cls} onClick={() => { if (!check) setAnswer(oi) }} disabled={!!check} aria-pressed={answer === oi}>
                <span className="option-letter">{String.fromCharCode(65 + oi)}</span> {opt}
              </button>
            )
          })}

          {q.type === 'true_false' && [true, false].map((val) => {
            let cls = 'option-btn'
            if (check) {
              const correctVal = String(check.correct_answer).toLowerCase() === 'true'
              if (val === correctVal) cls += ' correct'
              else if (val === answer) cls += ' wrong'
            } else if (answer === val) cls += ' selected'
            return (
              <button key={String(val)} className={cls} onClick={() => { if (!check) setAnswer(val) }} disabled={!!check} aria-pressed={answer === val}>
                <span className="option-letter">{val ? 'T' : 'F'}</span> {val ? 'True' : 'False'}
              </button>
            )
          })}

          {(q.type === 'fill_blank' || q.type === 'short_answer' || q.type === 'conceptual' || q.type === 'application') && (
            q.type === 'fill_blank' ? (
              <input className="input" value={draft} onChange={(e) => { setDraft(e.target.value); setAnswer(e.target.value) }} placeholder="Type the missing word…" disabled={!!check} />
            ) : (
              <textarea className="input" value={draft} onChange={(e) => { setDraft(e.target.value); setAnswer(e.target.value) }} placeholder="Write your answer in your own words…" disabled={!!check} style={{ minHeight: 120 }} />
            )
          )}

          {check && (
            <div className={`feedback ${check.correct ? 'ok' : 'bad'}`}>
              <div><strong>{check.correct ? 'Correct!' : 'Not correct yet.'}</strong> {check.feedback}</div>
              {!check.correct && <div style={{ marginTop: '.3rem' }}><strong>Correct answer:</strong> {check.correct_answer}</div>}
              {check.explanation && <div style={{ marginTop: '.3rem' }}><strong>Why:</strong> {check.explanation}</div>}
              {check.source_label && <div className="muted" style={{ marginTop: '.3rem', fontSize: '.84rem' }}>Source: {check.source_label}</div>}
            </div>
          )}

          <div className="row-between" style={{ marginTop: '1rem' }}>
            <button className="btn btn-ghost" onClick={() => setIndex(Math.max(0, index - 1))} disabled={index === 0}><ArrowLeft size={16} /> Previous</button>
            <div className="row">
              {!check && <button className="btn btn-primary" onClick={doCheck} disabled={!isAnswered(answer) || checking}>{checking ? 'Checking…' : 'Check answer'}</button>}
              {isLast ? (
                <button className="btn btn-olive" onClick={submit} disabled={submitting}>{submitting ? 'Scoring…' : 'Finish & see score'}</button>
              ) : (
                <button className="btn btn-outline" onClick={() => setIndex(index + 1)}>Next <ArrowRight size={16} /></button>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="row" style={{ justifyContent: 'center' }}>
        {questions.map((qq: any, i: number) => (
          <button key={qq.id} className={`pill ${i === index ? 'active' : ''}`} style={{ minWidth: 40, padding: '.3rem .55rem' }} onClick={() => setIndex(i)} aria-label={`Go to question ${i + 1}`}>
            {i + 1}{isAnswered(answers[qq.id]) ? ' •' : ''}
          </button>
        ))}
      </div>
    </div>
  )
}
