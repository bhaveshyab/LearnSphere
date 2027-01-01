/* Small typed-ish API client for the LearnSphere backend. */
export const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')
const TOKEN_KEY = 'learnsphere_token'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}
export function setToken(token: string | null) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

type Opts = {
  method?: string
  body?: any
  form?: FormData
  auth?: boolean
  raw?: boolean
  signal?: AbortSignal
}

export async function api<T = any>(path: string, opts: Opts = {}): Promise<T> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (opts.auth !== false && token) headers.Authorization = `Bearer ${token}`
  let body: BodyInit | undefined
  if (opts.form) body = opts.form
  else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.body)
  }
  let res: Response
  try {
    res = await fetch(`${API_BASE}${path}`, { method: opts.method || 'GET', headers, body, signal: opts.signal })
  } catch (e: any) {
    if (e?.name === 'AbortError') throw e
    throw new ApiError('Cannot reach the LearnSphere server. Check that the backend is running and you are online.', 0)
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') detail = data.detail
      else if (Array.isArray(data.detail)) detail = data.detail.map((d: any) => d.msg || JSON.stringify(d)).join('; ')
      else if (data.detail) detail = JSON.stringify(data.detail)
    } catch {
      /* not JSON */
    }
    if (res.status === 401 && opts.auth !== false && getToken()) {
      setToken(null)
      window.dispatchEvent(new Event('learnsphere:unauthorized'))
    }
    throw new ApiError(detail, res.status)
  }
  if (opts.raw) return res as any
  const ct = res.headers.get('content-type') || ''
  if (ct.includes('application/json')) return res.json()
  return res.text() as any
}

/** Download a file from an authenticated endpoint. */
export async function download(path: string, fallbackName: string) {
  const res = await api<Response>(path, { raw: true })
  const blob = await res.blob()
  const cd = res.headers.get('content-disposition') || ''
  let name = fallbackName
  const star = /filename\*=UTF-8''([^;]+)/i.exec(cd)
  const plain = /filename="?([^";]+)"?/i.exec(cd)
  if (star) name = decodeURIComponent(star[1])
  else if (plain) name = plain[1]
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 4000)
}

export function errMsg(e: any): string {
  if (e instanceof ApiError) return e.message
  if (e?.message) return e.message
  return 'Something went wrong. Please try again.'
}

export const LANGUAGES = [
  { code: 'en', name: 'English' },
  { code: 'ta', name: 'Tamil' },
  { code: 'hi', name: 'Hindi' },
  { code: 'de', name: 'German' },
]

export function langName(code: string | undefined | null): string {
  return LANGUAGES.find((l) => l.code === code)?.name || code || 'English'
}

export const MODE_LABEL: Record<string, string> = {
  ai: 'AI-generated',
  ollama: 'AI-generated (Ollama)',
  extractive: 'Extractive (no LLM)',
  hybrid: 'Mixed (AI + extractive)',
  curated: 'Curated by LearnSphere editors',
}
