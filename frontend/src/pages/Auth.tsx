import { FormEvent, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Eye, EyeOff, Sparkles } from 'lucide-react'
import { api, errMsg } from '../api'
import { useAuth } from '../auth'
import { Lumi, Logo } from '../ui'

function AuthShell({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <div className="auth-page">
      <aside className="auth-side">
        <Link to="/" className="brand" style={{ color: '#FFFDF8' }}><Logo /><span style={{ color: '#FFFDF8' }}>LearnSphere</span></Link>
        <div>
          <h2>Learn anything.<br />Understand everything.</h2>
          <p>Your PDFs, notes, videos and web pages become cited lessons, quizzes and flashcards — with a tutor that shows its sources.</p>
          <div style={{ marginTop: '1rem' }}><Lumi size={150} mood="cheer" /></div>
        </div>
        <p style={{ fontSize: '.82rem', margin: 0 }}>Runs on your local Ollama model or a cloud provider you configure, or in an honest extractive mode with no LLM.</p>
      </aside>
      <main className="auth-main">
        <div className="auth-card">
          <Link to="/" className="btn btn-ghost btn-sm" style={{ marginBottom: '.6rem' }}><ArrowLeft size={16} /> Home</Link>
          <h1 style={{ fontSize: '1.8rem', marginBottom: '.25rem' }}>{title}</h1>
          {subtitle && <p className="muted" style={{ marginBottom: '1.1rem' }}>{subtitle}</p>}
          {children}
        </div>
      </main>
    </div>
  )
}

function useGoogle() {
  const [enabled, setEnabled] = useState(false)
  useEffect(() => {
    api('/api/auth/status', { auth: false }).then((s) => setEnabled(!!s.google_enabled)).catch(() => undefined)
  }, [])
  const start = async () => {
    try {
      const res = await api('/api/auth/oauth/google/start', { auth: false })
      if (res.authorize_url) window.location.href = res.authorize_url
    } catch (e) {
      alert(errMsg(e))
    }
  }
  return { enabled, start }
}

function PasswordInput({ value, onChange, placeholder = 'Your password', autoComplete = 'current-password' }: { value: string; onChange: (v: string) => void; placeholder?: string; autoComplete?: string }) {
  const [show, setShow] = useState(false)
  return (
    <div style={{ position: 'relative' }}>
      <input className="input" type={show ? 'text' : 'password'} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} autoComplete={autoComplete} style={{ paddingRight: '2.6rem' }} required />
      <button type="button" className="icon-btn" style={{ position: 'absolute', right: 4, top: '50%', transform: 'translateY(-50%)', fontSize: '1rem' }} onClick={() => setShow((s) => !s)} aria-label={show ? 'Hide password' : 'Show password'}>
        {show ? <EyeOff size={18} /> : <Eye size={18} />}
      </button>
    </div>
  )
}

export function LoginPage() {
  const { setSession } = useAuth()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const google = useGoogle()
  const next = params.get('next') || '/home'

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const res = await api('/api/auth/login', { method: 'POST', body: { email, password }, auth: false })
      await setSession(res.access_token, res.user)
      nav(next, { replace: true })
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Welcome back" subtitle="Sign in to continue your learning.">
      {error && <div className="form-error" role="alert">{error}</div>}
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="login-email">Email</label>
          <input id="login-email" className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" required />
        </div>
        <div className="field">
          <label htmlFor="login-password">Password</label>
          <PasswordInput value={password} onChange={setPassword} />
        </div>
        <div className="row-between" style={{ marginBottom: '.9rem' }}>
          <span />
          <Link to="/forgot" style={{ fontSize: '.86rem', fontWeight: 700 }}>Forgot password?</Link>
        </div>
        <button className="btn btn-primary btn-block btn-lg" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
      </form>
      {google.enabled && (
        <>
          <div className="divider" />
          <button className="btn btn-outline btn-block" onClick={google.start}>Continue with Google</button>
        </>
      )}
      <p className="muted" style={{ textAlign: 'center', marginTop: '1rem', marginBottom: 0 }}>
        New to LearnSphere? <Link to="/register" style={{ fontWeight: 800 }}>Create an account</Link>
      </p>
    </AuthShell>
  )
}

export function RegisterPage() {
  const { setSession } = useAuth()
  const nav = useNavigate()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const google = useGoogle()

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (password.length < 8) {
      setError('Use a password with at least 8 characters.')
      return
    }
    setBusy(true)
    try {
      const res = await api('/api/auth/register', { method: 'POST', body: { name, email, password }, auth: false })
      await setSession(res.access_token, res.user)
      nav('/onboarding', { replace: true })
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Create your account" subtitle="Free to start. Your material stays yours.">
      {error && <div className="form-error" role="alert">{error}</div>}
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="reg-name">Name</label>
          <input id="reg-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Your name" autoComplete="name" required minLength={2} />
        </div>
        <div className="field">
          <label htmlFor="reg-email">Email</label>
          <input id="reg-email" className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" required />
        </div>
        <div className="field">
          <label htmlFor="reg-password">Password</label>
          <PasswordInput value={password} onChange={setPassword} placeholder="At least 8 characters" autoComplete="new-password" />
        </div>
        <button className="btn btn-primary btn-block btn-lg" disabled={busy}>{busy ? 'Creating account…' : 'Create account'}</button>
      </form>
      {google.enabled && (
        <>
          <div className="divider" />
          <button className="btn btn-outline btn-block" onClick={google.start}>Continue with Google</button>
        </>
      )}
      <p className="muted" style={{ textAlign: 'center', marginTop: '1rem', marginBottom: 0 }}>
        Already have an account? <Link to="/login" style={{ fontWeight: 800 }}>Sign in</Link>
      </p>
    </AuthShell>
  )
}

export function ForgotPage() {
  const [email, setEmail] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<any | null>(null)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const res = await api('/api/auth/forgot-password', { method: 'POST', body: { email }, auth: false })
      setResult(res)
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Reset your password" subtitle="Enter your email and we will create a reset link.">
      {error && <div className="form-error" role="alert">{error}</div>}
      {result ? (
        <div>
          <div className="form-success">{result.message}</div>
          {result.reset_link && (
            <div className="stack-sm">
              <p className="muted">Email is not set up on this server. Use this link directly (valid for 30 minutes):</p>
              <Link to={`/reset?token=${encodeURIComponent(result.dev_reset_token || '')}`} className="btn btn-primary btn-block">Open reset link</Link>
              <code style={{ fontSize: '.76rem', wordBreak: 'break-all', background: 'var(--bg)', padding: '.5rem', borderRadius: 10 }}>{result.reset_link}</code>
            </div>
          )}
          <Link to="/login" className="btn btn-ghost btn-block" style={{ marginTop: '.8rem' }}>Back to sign in</Link>
        </div>
      ) : (
        <form onSubmit={submit}>
          <div className="field">
            <label htmlFor="forgot-email">Email</label>
            <input id="forgot-email" className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" required />
          </div>
          <button className="btn btn-primary btn-block btn-lg" disabled={busy}>{busy ? 'Sending…' : 'Send reset link'}</button>
          <Link to="/login" className="btn btn-ghost btn-block" style={{ marginTop: '.5rem' }}>Back to sign in</Link>
        </form>
      )}
    </AuthShell>
  )
}

export function ResetPage() {
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const { setSession } = useAuth()
  const nav = useNavigate()
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (password.length < 8) return setError('Use a password with at least 8 characters.')
    if (password !== confirm) return setError('The two passwords do not match.')
    setBusy(true)
    try {
      const res = await api('/api/auth/reset-password', { method: 'POST', body: { token, new_password: password }, auth: false })
      await setSession(res.access_token, res.user)
      nav('/home', { replace: true })
    } catch (err) {
      setError(errMsg(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthShell title="Choose a new password" subtitle="Your reset link is valid for 30 minutes.">
      {!token && <div className="form-error">This page needs a reset token. <Link to="/forgot">Request a new link</Link>.</div>}
      {error && <div className="form-error" role="alert">{error}</div>}
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="reset-pass">New password</label>
          <PasswordInput value={password} onChange={setPassword} placeholder="At least 8 characters" autoComplete="new-password" />
        </div>
        <div className="field">
          <label htmlFor="reset-confirm">Confirm new password</label>
          <input id="reset-confirm" className="input" type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password" required />
        </div>
        <button className="btn btn-primary btn-block btn-lg" disabled={busy || !token}>{busy ? 'Saving…' : 'Save new password'}</button>
      </form>
    </AuthShell>
  )
}

export function AuthCallbackPage() {
  const [params] = useSearchParams()
  const { setSession } = useAuth()
  const nav = useNavigate()
  const [error, setError] = useState('')

  useEffect(() => {
    const token = params.get('token')
    const err = params.get('error')
    if (err || !token) {
      setError(err || 'Sign-in did not return a token.')
      return
    }
    setSession(token).then(() => nav('/home', { replace: true })).catch((e) => setError(errMsg(e)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <AuthShell title="Signing you in…" subtitle="One moment.">
      {error ? (
        <>
          <div className="form-error" role="alert">{error}</div>
          <Link to="/login" className="btn btn-primary btn-block">Back to sign in</Link>
        </>
      ) : (
        <div className="loading-block"><span className="spinner" /><p><Sparkles size={14} /> Finishing sign-in…</p></div>
      )}
    </AuthShell>
  )
}
