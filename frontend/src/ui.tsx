import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { API_BASE, api, errMsg, getToken } from './api'

/* ---------- Brand ---------- */

export function Logo({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 512 512" aria-hidden="true" className="logo-mark">
      <rect width="512" height="512" rx="120" fill="#6F4E37" />
      <circle cx="256" cy="256" r="172" fill="#FFFDF8" />
      <path d="M96 268c0-84 66-148 150-148h20c84 0 150 64 150 148 0 22-18 40-40 40H136c-22 0-40-18-40-40z" fill="#B98250" />
      <path d="M112 268c0-68 54-122 122-122h24c68 0 122 54 122 122z" fill="#D6B58C" />
      <circle cx="196" cy="252" r="20" fill="#3E2B22" />
      <circle cx="316" cy="252" r="20" fill="#3E2B22" />
      <circle cx="203" cy="245" r="6" fill="#FFFDF8" />
      <circle cx="323" cy="245" r="6" fill="#FFFDF8" />
      <path d="M236 300c10 12 30 12 40 0" stroke="#6F4E37" strokeWidth="10" strokeLinecap="round" fill="none" />
      <path d="M256 120c44 16 70 54 70 100h-44c0-30-10-52-26-68z" fill="#78916C" />
      <path d="M256 120c-44 16-70 54-70 100h44c0-30 10-52 26-68z" fill="#B96858" />
      <path d="M256 112v92" stroke="#3E2B22" strokeWidth="10" strokeLinecap="round" />
    </svg>
  )
}

/** Lumi, the LearnSphere owl mascot. */
export function Lumi({ size = 140, mood = 'happy' }: { size?: number; mood?: 'happy' | 'think' | 'cheer' }) {
  return (
    <svg width={size} height={size} viewBox="0 0 260 260" role="img" aria-label="Lumi the owl mascot">
      <ellipse cx="130" cy="236" rx="74" ry="12" fill="#EAE0D2" />
      <path d="M42 140c0-56 38-98 88-98s88 42 88 98c0 50-36 88-88 88s-88-38-88-88z" fill="#B98250" />
      <path d="M58 142c0-46 30-82 72-82s72 36 72 82c0 40-30 72-72 72s-72-32-72-72z" fill="#D6B58C" />
      <path d="M72 62c10 2 20 8 26 18-12 2-22-2-30-8z" fill="#6F4E37" />
      <path d="M188 62c-10 2-20 8-26 18 12 2 22-2 30-8z" fill="#6F4E37" />
      <circle cx="98" cy="134" r="19" fill="#FFFDF8" />
      <circle cx="162" cy="134" r="19" fill="#FFFDF8" />
      {mood === 'think' ? (
        <>
          <circle cx="104" cy="130" r="9" fill="#3E2B22" />
          <circle cx="168" cy="130" r="9" fill="#3E2B22" />
        </>
      ) : mood === 'cheer' ? (
        <>
          <path d="M88 134c6-10 14-10 20 0" stroke="#3E2B22" strokeWidth="6" fill="none" strokeLinecap="round" />
          <path d="M152 134c6-10 14-10 20 0" stroke="#3E2B22" strokeWidth="6" fill="none" strokeLinecap="round" />
        </>
      ) : (
        <>
          <circle cx="98" cy="134" r="9" fill="#3E2B22" />
          <circle cx="162" cy="134" r="9" fill="#3E2B22" />
          <circle cx="101" cy="131" r="3" fill="#FFFDF8" />
          <circle cx="165" cy="131" r="3" fill="#FFFDF8" />
        </>
      )}
      <path d="M130 146l-11 14h22z" fill="#D49B53" />
      <path d="M118 176c8 6 16 6 24 0" stroke="#6F4E37" strokeWidth="5" fill="none" strokeLinecap="round" />
      <ellipse cx="84" cy="160" rx="10" ry="6" fill="#B96858" opacity="0.45" />
      <ellipse cx="176" cy="160" rx="10" ry="6" fill="#B96858" opacity="0.45" />
      <path d="M130 42l10 14 16-4-4 16 10 12-16 2-6 16-10-12-10 12-6-16-16-2 10-12-4-16 16 4z" fill="#78916C" opacity={mood === 'cheer' ? 1 : 0} />
      <path d="M106 212c4-8 10-8 14 0" stroke="#6F4E37" strokeWidth="5" fill="none" strokeLinecap="round" />
      <path d="M140 212c4-8 10-8 14 0" stroke="#6F4E37" strokeWidth="5" fill="none" strokeLinecap="round" />
    </svg>
  )
}

/* ---------- Toasts ---------- */

type Toast = { id: number; text: string; kind: 'ok' | 'error' | 'info' }
const ToastCtx = createContext<{ toast: (text: string, kind?: Toast['kind']) => void }>({ toast: () => {} })

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([])
  const toast = useCallback((text: string, kind: Toast['kind'] = 'ok') => {
    const id = Date.now() + Math.random()
    setItems((prev) => [...prev, { id, text, kind }])
    setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== id)), 5200)
  }, [])
  return (
    <ToastCtx.Provider value={{ toast }}>
      {children}
      <div className="toast-wrap" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            <span>{t.text}</span>
            <button aria-label="Dismiss" onClick={() => setItems((prev) => prev.filter((x) => x.id !== t.id))}>×</button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  )
}

export function useToast() {
  return useContext(ToastCtx)
}

/* ---------- Small building blocks ---------- */

export function Spinner({ small = false }: { small?: boolean }) {
  return <span className={`spinner ${small ? 'spinner-sm' : ''}`} aria-hidden="true" />
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="loading-block">
      <Spinner />
      <p>{label}</p>
    </div>
  )
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  if (!message) return null
  return (
    <div className="error-note" role="alert">
      <span>{message}</span>
      {onRetry && (
        <button className="btn btn-ghost btn-sm" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}

export function EmptyState({ icon, title, text, action }: { icon?: React.ReactNode; title: string; text?: string; action?: React.ReactNode }) {
  return (
    <div className="empty-state">
      {icon && <div className="empty-icon">{icon}</div>}
      <h3>{title}</h3>
      {text && <p>{text}</p>}
      {action}
    </div>
  )
}

export function ProgressRing({ percent, size = 92, label, sublabel }: { percent: number; size?: number; label?: React.ReactNode; sublabel?: string }) {
  const p = Math.max(0, Math.min(100, percent || 0))
  const r = (size - 12) / 2
  const c = 2 * Math.PI * r
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg width={size} height={size}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#EAE0D2" strokeWidth="9" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#78916C" strokeWidth="9" strokeLinecap="round"
          strokeDasharray={c} strokeDashoffset={c - (c * p) / 100} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      <div className="ring-center">
        <strong>{label ?? `${Math.round(p)}%`}</strong>
        {sublabel && <small>{sublabel}</small>}
      </div>
    </div>
  )
}

export function ProgressBar({ percent, tone = 'olive' }: { percent: number; tone?: 'olive' | 'gold' | 'clay' }) {
  return (
    <div className="progress-bar" aria-label={`Progress ${Math.round(percent)}%`}>
      <div className={`progress-fill tone-${tone}`} style={{ width: `${Math.max(0, Math.min(100, percent || 0))}%` }} />
    </div>
  )
}

export function Modal({ open, onClose, title, children, wide = false }: { open: boolean; onClose: () => void; title?: string; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
    }
  }, [open, onClose])
  if (!open) return null
  // Portal to <body> so a modal opened from inside a paragraph does not create invalid HTML nesting.
  return createPortal(
    <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className={`modal ${wide ? 'modal-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title || 'Dialog'}>
        <div className="modal-head">
          <h3>{title}</h3>
          <button className="icon-btn" aria-label="Close" onClick={onClose}>×</button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>,
    document.body,
  )
}

export function ModeBadge({ mode, note }: { mode?: string | null; note?: string | null }) {
  if (!mode) return null
  const cls = mode === 'ai' || mode === 'ollama' ? 'badge-ai' : mode === 'hybrid' ? 'badge-hybrid' : mode === 'curated' ? 'badge-curated' : 'badge-extractive'
  const label = mode === 'ai' || mode === 'ollama' ? 'AI-generated · Ollama' : mode === 'hybrid' ? 'Mixed · AI + extractive' : mode === 'curated' ? 'Curated' : 'Extractive · no LLM'
  return <span className={`badge ${cls}`} title={note || undefined}>{label}</span>
}

/* ---------- Citations ---------- */

export function chunkAudioUrl(chunkId: string): string {
  return `${API_BASE}/api/audio/chunks/${chunkId}?token=${encodeURIComponent(getToken() || '')}`
}

export function CitationChips({ citations }: { citations?: any[] }) {
  const [chunk, setChunk] = useState<any | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const list = (citations || []).filter((c) => c && (c.label || c.quote))
  if (!list.length) return null
  const open = async (c: any) => {
    if (!c.chunk_id) {
      setChunk({ label: c.label, quote: c.quote, content: c.quote, locator: c.locator || {} })
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = await api(`/api/chunks/${c.chunk_id}`)
      setChunk({ ...data, quote: c.quote })
    } catch (e) {
      setChunk({ label: c.label, quote: c.quote, locator: c.locator || {} })
      setError(errMsg(e))
    } finally {
      setLoading(false)
    }
  }
  return (
    <>
      <span className="cite-row">
        {list.map((c, i) => (
          <button key={i} className="cite-chip" onClick={() => open(c)} title={c.label ? `Source: ${c.label}` : 'View source'}>
            <span className="cite-dot" />
            {c.label ? c.label.slice(0, 34) : 'Source'}
          </button>
        ))}
      </span>
      <Modal open={loading || !!chunk} onClose={() => { setChunk(null); setError('') }} title={chunk?.label || 'Source passage'}>
        {loading ? <Loading label="Opening source…" /> : chunk && (
          <div className="source-view">
            {error && <ErrorNote message={error} />}
            {chunk.document_title && <p className="muted">From: {chunk.document_title}{chunk.locator?.page ? ` · page ${chunk.locator.page}` : ''}</p>}
            {chunk.quote && (
              <blockquote className="source-quote">{chunk.quote}</blockquote>
            )}
            {chunk.content && chunk.content !== chunk.quote && (
              <>
                <h4>Full passage</h4>
                <p className="source-passage">{chunk.content}</p>
              </>
            )}
          </div>
        )}
      </Modal>
    </>
  )
}

/* ---------- Misc helpers ---------- */

export function fmtDate(iso?: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (isNaN(d.getTime())) return ''
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

export function fmtMinutes(mins?: number | null): string {
  const m = Math.round(mins || 0)
  if (m < 60) return `${m} min`
  const h = Math.floor(m / 60)
  const rem = m % 60
  return rem ? `${h} h ${rem} min` : `${h} h`
}

export function timeAgo(iso?: string | null): string {
  if (!iso) return ''
  const d = new Date(iso).getTime()
  if (isNaN(d)) return ''
  const s = Math.max(0, Math.floor((Date.now() - d) / 1000))
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  if (s < 86400 * 7) return `${Math.floor(s / 86400)} d ago`
  return fmtDate(iso)
}

export function fmtBytes(n?: number): string {
  const b = n || 0
  if (b < 1024) return `${b} B`
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`
  return `${(b / (1024 * 1024)).toFixed(1)} MB`
}

export const COURSE_TINTS = ['#B98250', '#78916C', '#D49B53', '#B96858', '#6F4E37', '#A58F7A']

export function CourseCover({ emoji, color, title, size = 'md' }: { emoji?: string | null; color?: string | null; title: string; size?: 'sm' | 'md' | 'lg' }) {
  const c = color || COURSE_TINTS[(title?.length || 0) % COURSE_TINTS.length]
  return (
    <div className={`course-cover cover-${size}`} style={{ background: c }} aria-hidden="true">
      <span>{emoji || '📘'}</span>
    </div>
  )
}
