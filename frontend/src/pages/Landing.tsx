import { Link } from 'react-router-dom'
import { ArrowRight, BookOpen, Brain, FileText, Languages, Mic, ShieldCheck, Sparkles, Users } from 'lucide-react'
import { Lumi, Logo } from '../ui'
import { useAuth } from '../auth'

const FEATURES = [
  { icon: <FileText size={22} />, title: 'Bring your own material', text: 'Upload PDFs, EPUB, DOCX, TXT or Markdown. Paste notes. Add a web page or YouTube link.' },
  { icon: <Sparkles size={22} />, title: 'Courses with real citations', text: 'Turn your sources into chapters and lessons. Every key claim links back to the exact passage.' },
  { icon: <Brain size={22} />, title: 'Tutor, quizzes, flashcards', text: 'Ask questions about your material, test yourself, and review with spaced repetition.' },
  { icon: <Mic size={22} />, title: 'Listen and speak', text: 'Hear lessons read aloud, ask questions by voice, and learn in English, Tamil, Hindi or German.' },
  { icon: <ShieldCheck size={22} />, title: 'Honest by design', text: 'AI runs on your local Ollama model or a cloud provider you configure. When no model is available, the app says so and uses a clearly labelled extractive builder.' },
  { icon: <Users size={22} />, title: 'Study together', text: 'Share courses with a study group, take on challenges, and keep a group streak.' },
]

export default function Landing() {
  const { user } = useAuth()
  return (
    <div>
      <nav className="landing-nav">
        <Link to="/" className="brand"><Logo /><span>LearnSphere<small>Learn anything. Understand everything.</small></span></Link>
        <div className="row">
          {user ? (
            <Link to="/home" className="btn btn-primary">Open dashboard</Link>
          ) : (
            <>
              <Link to="/login" className="btn btn-ghost">Sign in</Link>
              <Link to="/register" className="btn btn-primary">Get started</Link>
            </>
          )}
        </div>
      </nav>

      <header className="landing-hero">
        <div>
          <span className="tagline"><Sparkles size={14} /> Learn anything. Understand everything.</span>
          <h1>Your own study material becomes a course you can <em>actually understand</em>.</h1>
          <p className="lead">
            LearnSphere turns the PDFs, notes, videos and web pages you already have into short, cited lessons —
            with an AI tutor, quizzes, flashcards and audio that all point back to your source.
          </p>
          <div className="row">
            <Link to={user ? '/create' : '/register'} className="btn btn-primary btn-lg">Start learning free <ArrowRight size={18} /></Link>
            <Link to={user ? '/discover' : '/login'} className="btn btn-outline btn-lg"><BookOpen size={18} /> {user ? 'Browse Discover' : 'I have an account'}</Link>
          </div>
        </div>
        <div className="landing-art">
          <Lumi size={210} mood="happy" />
          <div className="speech">Hi, I'm Lumi! Drop in a PDF and I'll build you a course. 🦉</div>
          <div className="row" style={{ fontSize: '.78rem', fontWeight: 800, color: '#6F4E37' }}>
            <span className="badge badge-ai">Cited lessons</span>
            <span className="badge badge-curated">Spaced repetition</span>
            <span className="badge badge-hybrid">Voice Q&amp;A</span>
          </div>
        </div>
      </header>

      <section className="landing-section">
        <div style={{ textAlign: 'center', maxWidth: 640, margin: '0 auto 1.6rem' }}>
          <h2>Built for real studying, not demo answers</h2>
          <p className="muted">Use your local Ollama model, a cloud provider you configure, or the honest extractive mode with no LLM at all. The app always tells you which one made your lesson.</p>
        </div>
        <div className="grid grid-3">
          {FEATURES.map((f) => (
            <div key={f.title} className="feature-card">
              <div className="feature-icon">{f.icon}</div>
              <h3>{f.title}</h3>
              <p className="muted" style={{ margin: 0 }}>{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="landing-section">
        <div className="card" style={{ display: 'flex', gap: '1.4rem', alignItems: 'center', flexWrap: 'wrap', background: 'linear-gradient(135deg,#FBF3E6,#F1E4D2)' }}>
          <Lumi size={110} mood="think" />
          <div style={{ flex: 1, minWidth: 240 }}>
            <h2 style={{ marginBottom: '.3rem' }}>Works offline. Works with your tools.</h2>
            <p className="muted">Install LearnSphere as an app from your browser. Keep lessons for offline reading. Export to Markdown, PDF, Obsidian, Anki, Readwise or Notion.</p>
          </div>
          <Link to={user ? '/home' : '/register'} className="btn btn-accent btn-lg">Get started <ArrowRight size={18} /></Link>
        </div>
      </section>

      <footer className="landing-footer">
        <div className="row" style={{ justifyContent: 'center', marginBottom: '.5rem' }}>
          <Logo size={24} /> <strong>LearnSphere</strong>
        </div>
        Learn anything. Understand everything. · <Link to="/login">Sign in</Link> · <Link to="/register">Create account</Link>
      </footer>
    </div>
  )
}
