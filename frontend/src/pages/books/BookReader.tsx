import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeft, Bookmark, BookmarkPlus, ChevronLeft, ChevronRight, Highlighter, List, ListTree, MessageCircleQuestion,
  Minus, NotebookPen, Plus, Search, Settings2, Sparkles, StickyNote, Trash2, X,
} from 'lucide-react'
import * as pdfjsLib from 'pdfjs-dist'
import pdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { api, errMsg } from '../../api'
import { ErrorNote, Loading, Modal, useToast } from '../../ui'
import { ReaderModeBadge } from './shared'

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorker

type ReaderSettings = {
  theme: 'light' | 'sepia' | 'dark'
  fontSize: number
  fontFamily: 'serif' | 'sans'
  lineHeight: number
}
const DEFAULT_SETTINGS: ReaderSettings = { theme: 'sepia', fontSize: 19, fontFamily: 'serif', lineHeight: 1.8 }
const SETTINGS_KEY = 'learnsphere_reader_settings_v1'

function loadSettings(): ReaderSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (raw) return { ...DEFAULT_SETTINGS, ...JSON.parse(raw) }
  } catch { /* ignore */ }
  return DEFAULT_SETTINGS
}

const clamp = (n: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, n))

/** Wrap the first occurrence of each highlight quote in <mark> elements inside a DOM root. */
function applyHighlightMarks(root: HTMLElement | null, sourceHtml: string, highlights: any[]) {
  if (!root) return
  root.innerHTML = sourceHtml
  for (const h of highlights) {
    const q = (h.quote || '').trim()
    if (q.length < 3) continue
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => {
        const p = n.parentElement
        if (p && p.closest('.reader-hl')) return NodeFilter.FILTER_REJECT
        return NodeFilter.FILTER_ACCEPT
      },
    })
    const nodes: Text[] = []
    while (walker.nextNode()) nodes.push(walker.currentNode as Text)
    if (!nodes.length) continue
    const full = nodes.map((n) => n.nodeValue || '').join('')
    const idx = full.toLowerCase().indexOf(q.toLowerCase())
    if (idx < 0) continue
    const end = idx + q.length
    let pos = 0
    const targets: { node: Text; s: number; e: number }[] = []
    for (const n of nodes) {
      const len = (n.nodeValue || '').length
      const s = Math.max(idx, pos)
      const e = Math.min(end, pos + len)
      if (s < e) targets.push({ node: n, s: s - pos, e: e - pos })
      pos += len
    }
    for (const t of targets) {
      let n = t.node
      const total = (n.nodeValue || '').length
      if (t.e < total) n.splitText(t.e)
      if (t.s > 0) n = n.splitText(t.s)
      const mark = document.createElement('mark')
      mark.className = `reader-hl reader-hl-${h.color || 'gold'}`
      mark.dataset.hlId = h.id
      n.parentNode?.insertBefore(mark, n)
      mark.appendChild(n)
    }
  }
}

function AiResult({ tool, result, onJumpPage }: { tool: string; result: any; onJumpPage?: (page: number) => void }) {
  if (!result) return null
  if (tool === 'flashcards') {
    return (
      <div className="ai-result">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong>{result.title}</strong>
          <ReaderModeBadge mode={result.mode || 'extractive'} />
        </div>
        <p className="muted" style={{ margin: '.25rem 0' }}>{result.description}</p>
        <p style={{ margin: '.25rem 0' }}>{result.cards?.length || 0} cards are ready in your Flashcards.</p>
        <Link to={`/flashcards?deck=${result.id}`} className="btn btn-primary btn-sm">Open deck</Link>
      </div>
    )
  }
  if (tool === 'quiz') {
    return (
      <div className="ai-result">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong>{result.title}</strong>
          <ReaderModeBadge mode={result.mode || 'extractive'} />
        </div>
        <p style={{ margin: '.25rem 0' }}>{result.question_count || result.questions?.length || 0} questions are ready.</p>
        <Link to={`/quiz/${result.id}`} className="btn btn-primary btn-sm">Start quiz</Link>
      </div>
    )
  }
  if (tool === 'summary') {
    return (
      <div className="ai-result">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong>{result.chapter_title ? `Summary · ${result.chapter_title}` : 'Whole-book summary'}</strong>
          <ReaderModeBadge mode={result.mode} />
        </div>
        {result.disclaimer && <div className="ai-disclaimer">{result.disclaimer}</div>}
        {result.is_ai === false && result.mode === 'extractive' && (
          <div className="ai-disclaimer">Extractive mode: these sentences are quoted from the book. No AI was used.</div>
        )}
        <p className="ai-answer" style={{ whiteSpace: 'pre-wrap' }}>{result.summary}</p>
        {!!result.key_points?.length && (
          <div className="ai-block">
            <div className="rec-eyebrow">Key points</div>
            <ul className="discussion-list">
              {result.key_points.map((p: string, i: number) => <li key={i}>{p}</li>)}
            </ul>
          </div>
        )}
        {result.original_excerpt && (
          <div className="ai-original">
            <div className="rec-eyebrow">Original text excerpt</div>
            <blockquote className="source-quote">{result.original_excerpt}</blockquote>
          </div>
        )}
      </div>
    )
  }
  if (tool === 'discussion') {
    return (
      <div className="ai-result">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong>Discussion questions</strong>
          <ReaderModeBadge mode={result.mode} />
        </div>
        {result.disclaimer && <div className="ai-disclaimer">{result.disclaimer}</div>}
        <ol className="discussion-list">
          {(result.questions || []).map((q: any, i: number) => (
            <li key={i}>
              <div>{q.question}</div>
              {q.context && <blockquote className="source-quote" style={{ marginTop: '.3rem' }}>{q.context}</blockquote>}
              {q.chapter_title && <small className="muted">{q.chapter_title}</small>}
            </li>
          ))}
        </ol>
      </div>
    )
  }
  if (tool === 'explain') {
    return (
      <div className="ai-result">
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <strong>Passage explained</strong>
          <ReaderModeBadge mode={result.mode} />
        </div>
        {result.disclaimer && <div className="ai-disclaimer">{result.disclaimer}</div>}
        <p className="ai-answer" style={{ whiteSpace: 'pre-wrap' }}>{result.explanation}</p>
        {!!result.extra_notes?.length && (
          <ul className="discussion-list">
            {result.extra_notes.map((n: string, i: number) => <li key={i}>{n}</li>)}
          </ul>
        )}
        {!!result.citations?.length && (
          <div className="ai-citations">
            <div className="rec-eyebrow">Passages from the book</div>
            {result.citations.map((c: any, i: number) => (
              <blockquote key={i} className="source-quote">
                {c.quote}
                <footer className="muted" style={{ fontStyle: 'normal', marginTop: '.25rem', fontSize: '.78rem' }}>
                  {c.chapter_title || c.label || 'Book'}{c.page_number ? ` · page ${c.page_number}` : ''}
                </footer>
                {onJumpPage && c.page_number && (
                  <button className="btn btn-ghost btn-sm" style={{ marginTop: '.3rem' }} onClick={() => onJumpPage(c.page_number)}>Go to page {c.page_number}</button>
                )}
              </blockquote>
            ))}
          </div>
        )}
      </div>
    )
  }
  // ask
  return (
    <div className="ai-result">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <strong>Book assistant</strong>
        <ReaderModeBadge mode={result.mode} />
      </div>
      {result.notice && <div className="ai-disclaimer">{result.notice}</div>}
      {result.disclaimer && <div className="ai-disclaimer">{result.disclaimer}</div>}
      <p className="ai-answer" style={{ whiteSpace: 'pre-wrap' }}>{result.answer}</p>
      {!!result.citations?.length && (
        <div className="ai-citations">
          <div className="rec-eyebrow">Passages from the book</div>
          {result.citations.map((c: any, i: number) => (
            <blockquote key={i} className="source-quote">
              {c.quote}
              <footer className="muted" style={{ fontStyle: 'normal', marginTop: '.25rem', fontSize: '.78rem' }}>
                {c.chapter_title || c.label || 'Book'}{c.page_number ? ` · page ${c.page_number}` : ''}
              </footer>
              {onJumpPage && c.page_number && (
                <button className="btn btn-ghost btn-sm" style={{ marginTop: '.3rem' }} onClick={() => onJumpPage(c.page_number)}>Go to page {c.page_number}</button>
              )}
            </blockquote>
          ))}
        </div>
      )}
    </div>
  )
}

export default function BookReader() {
  const { id = '' } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()

  const [content, setContent] = useState<any | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [settings, setSettings] = useState<ReaderSettings>(loadSettings)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [panel, setPanel] = useState<'toc' | 'search' | 'journal' | 'ai' | null>(null)
  const [journalTab, setJournalTab] = useState<'bookmarks' | 'highlights' | 'notes'>('bookmarks')
  const [chapterIndex, setChapterIndex] = useState(0)
  const [scrollPct, setScrollPct] = useState(0)
  const [pdfPage, setPdfPage] = useState(1)
  const [pdfDoc, setPdfDoc] = useState<any | null>(null)
  const [pdfLoading, setPdfLoading] = useState(false)
  const [pdfError, setPdfError] = useState('')
  const [pdfPageText, setPdfPageText] = useState('')
  const [pageWidth, setPageWidth] = useState(720)
  const [progress, setProgress] = useState<any | null>(null)
  const [bookmarks, setBookmarks] = useState<any[]>([])
  const [highlights, setHighlights] = useState<any[]>([])
  const [notes, setNotes] = useState<any[]>([])
  const [selection, setSelection] = useState<{ quote: string; x: number; y: number } | null>(null)
  const [noteDraft, setNoteDraft] = useState<{ open: boolean; quote: string; content: string }>({ open: false, quote: '', content: '' })

  const [searchQ, setSearchQ] = useState('')
  const [searchBusy, setSearchBusy] = useState(false)
  const [searchResults, setSearchResults] = useState<any[] | null>(null)
  const [searchError, setSearchError] = useState('')

  const [aiTool, setAiTool] = useState<'ask' | 'summary' | 'explain' | 'discussion' | 'flashcards' | 'quiz'>('ask')
  const [aiScope, setAiScope] = useState(true)
  const [aiInput, setAiInput] = useState('')
  const [aiPassage, setAiPassage] = useState('')
  const [aiAskMode, setAiAskMode] = useState<'ask' | 'explain' | 'discussion'>('ask')
  const [aiResult, setAiResult] = useState<any | null>(null)
  const [aiResultTool, setAiResultTool] = useState('ask')
  const [aiBusy, setAiBusy] = useState(false)
  const [aiError, setAiError] = useState('')

  const articleRef = useRef<HTMLDivElement | null>(null)
  const pdfTextRef = useRef<HTMLDivElement | null>(null)
  const stageRef = useRef<HTMLDivElement | null>(null)
  const pdfCanvasRef = useRef<HTMLCanvasElement | null>(null)
  const pdfRenderTask = useRef<any>(null)
  const chapterRef = useRef(0)
  const pageRef = useRef(1)
  const scrollRef = useRef(0)
  const secondsRef = useRef(0)
  const pendingPagesRef = useRef(0)
  const loadedRef = useRef(false)
  const restoreRef = useRef<{ chapterId?: string | null; page?: number; scroll?: number; done: boolean }>({ done: false })
  const contentRef = useRef<any>(null)

  const chapters: any[] = content?.chapters || []
  const isPdf = content?.format === 'pdf'
  const chapter = chapters[chapterIndex]
  const chapterHtml = useMemo(() => chapter?.html || '', [chapter])

  chapterRef.current = chapterIndex
  pageRef.current = pdfPage
  scrollRef.current = scrollPct
  contentRef.current = content

  const flushProgress = useCallback(async (force = false) => {
    const c = contentRef.current
    if (!c) return
    const secs = secondsRef.current
    const pages = pendingPagesRef.current
    if (!force && secs <= 0 && pages <= 0) return
    secondsRef.current = 0
    pendingPagesRef.current = 0
    const chs: any[] = c.chapters || []
    const pdf = c.format === 'pdf'
    const body: any = { seconds_delta: Math.min(3600, Math.max(0, Math.round(secs))), pages_delta: Math.max(0, Math.round(pages * 10) / 10) }
    if (pdf) {
      body.page = pageRef.current
      body.chapter_position = pageRef.current - 1
      if (chs[pageRef.current - 1]) body.chapter_id = chs[pageRef.current - 1].id
    } else {
      const ci = clamp(chapterRef.current, 0, Math.max(0, chs.length - 1))
      if (chs[ci]) body.chapter_id = chs[ci].id
      body.chapter_position = ci
      body.scroll_percent = scrollRef.current
      body.progress_percent = chs.length ? clamp(((ci + scrollRef.current / 100) / chs.length) * 100, 0, 100) : 0
    }
    try {
      const res = await api(`/api/books/${id}/progress`, { method: 'POST', body })
      setProgress(res.progress)
    } catch { /* progress flush is best-effort */ }
  }, [id])

  // Load content
  const load = useCallback(() => {
    setLoading(true)
    setError('')
    loadedRef.current = false
    restoreRef.current = { done: false }
    api(`/api/books/${id}/content`).then((d) => {
      setContent(d)
      setBookmarks(d.reader?.bookmarks || [])
      setHighlights(d.reader?.highlights || [])
      setNotes(d.reader?.notes || [])
      const p = d.reader?.progress || {}
      setProgress(p)
      restoreRef.current = { chapterId: p.current_chapter_id || null, page: p.current_page || 1, scroll: p.scroll_percent || 0, done: false }
      const chs: any[] = d.chapters || []
      let startChapter = 0
      if (d.format === 'pdf') {
        const pg = clamp(Number(p.current_page || 1), 1, Math.max(1, chs.length))
        setPdfPage(pg)
        startChapter = pg - 1
      } else if (p.current_chapter_id) {
        const i = chs.findIndex((x) => x.id === p.current_chapter_id)
        startChapter = i >= 0 ? i : 0
      }
      setChapterIndex(Math.max(0, Math.min(chs.length - 1, startChapter)))
    }).catch((e) => setError(errMsg(e))).finally(() => setLoading(false))
  }, [id])

  useEffect(() => { load() }, [load])

  // Persist reader settings
  useEffect(() => {
    try { localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings)) } catch { /* ignore */ }
  }, [settings])

  // Reading timer: count seconds only while the tab is visible and content is loaded.
  useEffect(() => {
    if (!content) return
    const tick = window.setInterval(() => {
      if (document.visibilityState === 'visible') secondsRef.current += 1
    }, 1000)
    const flush = window.setInterval(() => { void flushProgress(false) }, 8000)
    const onVis = () => { if (document.visibilityState === 'hidden') void flushProgress(true) }
    document.addEventListener('visibilitychange', onVis)
    window.addEventListener('pagehide', onVis)
    return () => {
      window.clearInterval(tick)
      window.clearInterval(flush)
      document.removeEventListener('visibilitychange', onVis)
      window.removeEventListener('pagehide', onVis)
      void flushProgress(true)
    }
  }, [content, flushProgress])

  // Restore scroll position once after content loads.
  useEffect(() => {
    if (!content || isPdf) return
    const r = restoreRef.current
    if (r.done) return
    r.done = true
    const sc = Number(r.scroll || 0)
    if (sc > 1 && articleRef.current) {
      requestAnimationFrame(() => {
        const el = articleRef.current
        if (el) {
          const max = el.scrollHeight - el.clientHeight
          window.scrollTo({ top: el.offsetTop + (max * sc) / 100, behavior: 'auto' })
        }
      })
    }
  }, [content, isPdf])

  // Apply highlight marks in EPUB chapter HTML
  useEffect(() => {
    if (isPdf || !chapter) return
    applyHighlightMarks(articleRef.current, chapterHtml, highlights)
  }, [chapterHtml, highlights, chapterIndex, isPdf, chapter, settings.theme, settings.fontSize, settings.fontFamily])

  // Apply highlight marks in PDF page text panel
  useEffect(() => {
    if (!isPdf) return
    applyHighlightMarks(pdfTextRef.current, pdfPageText || '', highlights)
  }, [pdfPageText, highlights, isPdf, pdfPage])

  // ---- PDF loading ----
  useEffect(() => {
    if (!content || !isPdf) return
    let cancelled = false
    setPdfLoading(true)
    setPdfError('')
    ;(async () => {
      try {
        const res = await api<Response>(`/api/books/${id}/file`, { raw: true })
        const buf = await res.arrayBuffer()
        const doc = await pdfjsLib.getDocument({ data: buf }).promise
        if (cancelled) { try { await doc.destroy() } catch { /* ignore */ } return }
        setPdfDoc(doc)
      } catch (e) {
        if (!cancelled) setPdfError(errMsg(e))
      } finally {
        if (!cancelled) setPdfLoading(false)
      }
    })()
    return () => { cancelled = true }
  }, [content, isPdf, id])

  // Measure stage width
  useEffect(() => {
    if (!isPdf) return
    const measure = () => { if (stageRef.current) setPageWidth(Math.max(280, stageRef.current.clientWidth - 24)) }
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [isPdf, panel])

  // Render PDF page to canvas
  useEffect(() => {
    if (!pdfDoc || !isPdf || !pdfCanvasRef.current) return
    let cancelled = false
    ;(async () => {
      try {
        const page = await pdfDoc.getPage(pdfPage)
        if (cancelled || !pdfCanvasRef.current) return
        const base = page.getViewport({ scale: 1 })
        const scale = pageWidth / base.width
        const dpr = Math.min(2, window.devicePixelRatio || 1)
        const viewport = page.getViewport({ scale: scale * dpr })
        const canvas = pdfCanvasRef.current
        canvas.width = Math.floor(viewport.width)
        canvas.height = Math.floor(viewport.height)
        canvas.style.width = `${Math.floor(viewport.width / dpr)}px`
        canvas.style.height = `${Math.floor(viewport.height / dpr)}px`
        const ctx = canvas.getContext('2d')
        if (!ctx) return
        if (pdfRenderTask.current) { try { pdfRenderTask.current.cancel() } catch { /* ignore */ } }
        const task = page.render({ canvasContext: ctx, viewport } as any)
        pdfRenderTask.current = task
        await task.promise
        try {
          const tc = await page.getTextContent()
          if (!cancelled) {
            const text = (tc.items || []).map((it: any) => it.str || '').join(' ').replace(/\s+/g, ' ').trim()
            const fallback = chapters[pdfPage - 1]?.text || ''
            setPdfPageText(text || fallback)
          }
        } catch {
          if (!cancelled) setPdfPageText(chapters[pdfPage - 1]?.text || '')
        }
      } catch (e: any) {
        if (!cancelled && e?.name !== 'RenderingCancelledException') setPdfError(errMsg(e))
      }
    })()
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pdfDoc, pdfPage, pageWidth, isPdf])

  // ---- Navigation ----
  const goChapter = useCallback((index: number, scrollToTop = true) => {
    const chs: any[] = contentRef.current?.chapters || []
    if (!chs.length) return
    const i = clamp(index, 0, chs.length - 1)
    setChapterIndex(i)
    chapterRef.current = i
    setSelection(null)
    pendingPagesRef.current += Math.min(3, (chs[i]?.char_count || 0) / 1500)
    if (scrollToTop) window.scrollTo({ top: 0, behavior: 'auto' })
  }, [])

  const goPage = useCallback((p: number) => {
    const chs: any[] = contentRef.current?.chapters || []
    const total = Math.max(1, chs.length)
    const next = clamp(p, 1, total)
    setPdfPage((prev) => {
      if (next !== prev) {
        pendingPagesRef.current += 1
        pageRef.current = next
        setChapterIndex(next - 1)
        chapterRef.current = next - 1
        setSelection(null)
        window.scrollTo({ top: 0, behavior: 'auto' })
      }
      return next
    })
  }, [])

  const onScroll = useCallback(() => {
    if (!contentRef.current || contentRef.current.format === 'pdf') return
    const el = document.documentElement
    const max = el.scrollHeight - el.clientHeight
    const pct = max > 0 ? clamp((el.scrollTop / max) * 100, 0, 100) : 0
    setScrollPct((prev) => (Math.abs(prev - pct) > 1.5 || pct === 0 || pct === 100 ? Math.round(pct) : prev))
  }, [])

  useEffect(() => {
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [onScroll])

  // Keyboard nav
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return
      if (panel) return
      if (e.key === 'ArrowRight') {
        if (isPdf) goPage(pdfPage + 1)
        else goChapter(chapterIndex + 1)
      } else if (e.key === 'ArrowLeft') {
        if (isPdf) goPage(pdfPage - 1)
        else goChapter(chapterIndex - 1)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isPdf, pdfPage, chapterIndex, goPage, goChapter, panel])

  // ---- Selection toolbar ----
  const onMouseUp = useCallback(() => {
    const sel = window.getSelection()
    if (!sel || sel.isCollapsed) { setSelection(null); return }
    const quote = sel.toString().replace(/\s+/g, ' ').trim()
    if (quote.length < 3) { setSelection(null); return }
    const anchor = sel.anchorNode
    const root = isPdf ? pdfTextRef.current : articleRef.current
    const inRoot = root && anchor && (root === anchor || root.contains(anchor))
    if (!inRoot) { setSelection(null); return }
    const range = sel.getRangeAt(0)
    const rect = range.getBoundingClientRect()
    setSelection({
      quote: quote.slice(0, 6000),
      x: clamp(rect.left + rect.width / 2, 130, window.innerWidth - 130),
      y: clamp(rect.top - 8, 70, window.innerHeight - 60),
    })
  }, [isPdf])

  useEffect(() => {
    const clear = (e: MouseEvent) => {
      const t = e.target as HTMLElement | null
      if (t && t.closest('.selection-toolbar')) return
      if (t && t.closest('.reader-content, .pdf-page-text')) return
      setSelection(null)
    }
    document.addEventListener('mousedown', clear)
    return () => document.removeEventListener('mousedown', clear)
  }, [])

  const clearSelection = () => {
    try { window.getSelection()?.removeAllRanges() } catch { /* ignore */ }
    setSelection(null)
  }

  const addHighlight = async (color: string) => {
    if (!selection) return
    try {
      const h = await api(`/api/books/${id}/highlights`, {
        method: 'POST',
        body: {
          chapter_id: chapter?.id || null,
          page_number: isPdf ? pdfPage : null,
          chapter_position: isPdf ? pdfPage - 1 : chapterIndex,
          quote: selection.quote,
          color,
        },
      })
      setHighlights((prev) => [h, ...prev])
      toast('Highlight saved.')
      clearSelection()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const openNoteFromSelection = () => {
    if (!selection) return
    setNoteDraft({ open: true, quote: selection.quote, content: '' })
    clearSelection()
  }

  const saveNote = async () => {
    if (!noteDraft.content.trim()) return
    try {
      const n = await api(`/api/books/${id}/notes`, {
        method: 'POST',
        body: {
          chapter_id: chapter?.id || null,
          page_number: isPdf ? pdfPage : null,
          chapter_position: isPdf ? pdfPage - 1 : chapterIndex,
          quote: noteDraft.quote,
          content: noteDraft.content.trim(),
        },
      })
      setNotes((prev) => [n, ...prev])
      setNoteDraft({ open: false, quote: '', content: '' })
      toast('Note saved.')
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const removeBookmark = async (bmId: string) => {
    try {
      await api(`/api/books/${id}/bookmarks/${bmId}`, { method: 'DELETE' })
      setBookmarks((prev) => prev.filter((x) => x.id !== bmId))
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const removeHighlight = async (hlId: string) => {
    try {
      await api(`/api/books/${id}/highlights/${hlId}`, { method: 'DELETE' })
      setHighlights((prev) => prev.filter((x) => x.id !== hlId))
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const removeNote = async (noteId: string) => {
    try {
      await api(`/api/books/${id}/notes/${noteId}`, { method: 'DELETE' })
      setNotes((prev) => prev.filter((x) => x.id !== noteId))
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const addBookmarkHere = async () => {
    try {
      const bm = await api(`/api/books/${id}/bookmarks`, {
        method: 'POST',
        body: {
          chapter_id: chapter?.id || null,
          chapter_position: isPdf ? pdfPage - 1 : chapterIndex,
          page_number: isPdf ? pdfPage : null,
          position: String(isPdf ? pdfPage : scrollPct),
          label: isPdf ? `Page ${pdfPage}` : `${chapter?.title || `Chapter ${chapterIndex + 1}`} · ${scrollPct}%`,
        },
      })
      setBookmarks((prev) => [bm, ...prev])
      toast('Bookmark added.')
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const jumpToBookmark = (bm: any) => {
    if (isPdf) {
      goPage(bm.page_number || 1)
    } else {
      const chs: any[] = contentRef.current?.chapters || []
      const i = bm.chapter_id ? chs.findIndex((x) => x.id === bm.chapter_id) : (bm.chapter_position || 0)
      goChapter(i >= 0 ? i : 0, false)
      const pos = Number(bm.position || 0)
      if (pos > 0) {
        setTimeout(() => {
          const el = articleRef.current
          if (el) {
            const max = el.scrollHeight - el.clientHeight
            window.scrollTo({ top: el.offsetTop + (max * pos) / 100, behavior: 'auto' })
          }
        }, 60)
      }
    }
    setPanel(null)
  }

  const jumpHighlight = (h: any) => {
    if (isPdf) {
      if (h.page_number) goPage(h.page_number)
    } else {
      const chs: any[] = contentRef.current?.chapters || []
      const i = h.chapter_id ? chs.findIndex((x) => x.id === h.chapter_id) : 0
      goChapter(i >= 0 ? i : 0, false)
    }
    setPanel(null)
  }

  // ---- In-book search ----
  const runSearch = async (e: React.FormEvent) => {
    e.preventDefault()
    const q = searchQ.trim()
    if (q.length < 2) return
    setSearchBusy(true)
    setSearchError('')
    try {
      const res = await api(`/api/books/${id}/search?q=${encodeURIComponent(q)}`)
      setSearchResults(res.results || [])
    } catch (err) {
      setSearchError(errMsg(err))
      setSearchResults([])
    } finally { setSearchBusy(false) }
  }

  const jumpToHit = (hit: any) => {
    if (isPdf) {
      goPage(hit.page_number || 1)
    } else {
      const chs: any[] = contentRef.current?.chapters || []
      const i = hit.chapter_id ? chs.findIndex((x) => x.id === hit.chapter_id) : (hit.chapter_position || 0)
      goChapter(i >= 0 ? i : 0)
    }
    setPanel(null)
  }

  // ---- AI tools ----
  const runAi = async (toolOverride?: string, passageOverride?: string) => {
    const tool = (toolOverride || aiTool) as typeof aiTool
    const scopeChapterId = aiScope ? (chapter?.id || null) : null
    const passage = passageOverride !== undefined ? passageOverride : aiPassage
    setAiError('')
    setAiResult(null)
    setAiBusy(true)
    try {
      let res: any
      if (tool === 'ask') {
        if (!aiInput.trim()) { setAiBusy(false); setAiError('Type a question about the book.'); return }
        res = await api(`/api/books/${id}/ai/ask`, { method: 'POST', body: { question: aiInput.trim(), chapter_id: aiScope ? (chapter?.id || null) : null, mode: aiAskMode } })
      } else if (tool === 'summary') {
        res = await api(`/api/books/${id}/ai/summary`, { method: 'POST', body: { chapter_id: aiScope ? (chapter?.id || null) : null } })
      } else if (tool === 'explain') {
        const p = (passage || aiPassage || '').trim()
        if (p.length < 10) { setAiBusy(false); setAiError('Select or paste a passage first.'); return }
        res = await api(`/api/books/${id}/ai/explain`, { method: 'POST', body: { passage: p, chapter_id: chapter?.id || null, page_number: isPdf ? pdfPage : null } })
      } else if (tool === 'discussion') {
        res = await api(`/api/books/${id}/ai/discussion`, { method: 'POST', body: { chapter_id: scopeChapterId, count: 6, mode: 'auto' } })
      } else if (tool === 'flashcards') {
        res = await api(`/api/books/${id}/ai/flashcards`, { method: 'POST', body: { chapter_id: aiScope ? (chapter?.id || null) : null, passage: (passage || '').trim() || null, count: 8, mode: 'auto' } })
      } else if (tool === 'quiz') {
        res = await api(`/api/books/${id}/ai/quiz`, { method: 'POST', body: { chapter_id: scopeChapterId, count: 5, mode: 'auto' } })
      }
      setAiResult(res)
      setAiResultTool(tool)
    } catch (err) {
      setAiError(errMsg(err))
    } finally { setAiBusy(false) }
  }

  const openAiTool = (tool: typeof aiTool, passage = '') => {
    setAiTool(tool)
    setAiResult(null)
    setAiError('')
    if (passage) setAiPassage(passage)
    setPanel('ai')
  }

  const openFromSelection = (tool: 'explain' | 'flashcards' | 'ask') => {
    if (!selection) return
    const q = selection.quote
    clearSelection()
    if (tool === 'explain') {
      setAiPassage(q)
      openAiTool('explain', q)
    } else if (tool === 'flashcards') {
      openAiTool('flashcards', q)
    } else {
      setAiInput(`What does this passage mean: “${q.slice(0, 400)}”`)
      openAiTool('ask')
    }
  }

  if (loading) return <div className="reader-loading"><Loading label="Opening your book…" /></div>
  if (error && !content) {
    return (
      <div className="reader-loading">
        <div className="stack">
          <ErrorNote message={error} onRetry={load} />
          <Link to={`/books/${id}`} className="btn btn-ghost"><ArrowLeft size={15} /> Back to book</Link>
        </div>
      </div>
    )
  }
  if (!content) return null

  const progressPercent = isPdf
    ? chapters.length ? (pdfPage / chapters.length) * 100 : 0
    : chapters.length ? clamp(((chapterIndex + scrollPct / 100) / chapters.length) * 100, 0, 100) : 0
  const totalPages = chapters.length

  return (
    <div className={`reader reader-theme-${settings.theme}`} style={{ fontSize: settings.fontSize, fontFamily: settings.fontFamily === 'serif' ? 'Georgia, "Times New Roman", serif' : 'inherit' }}>
      <header className="reader-toolbar">
        <Link to={`/books/${id}`} className="reader-tb-btn" title="Back to book details" aria-label="Back to book details"><ArrowLeft size={18} /></Link>
        <div className="reader-tb-title">
          <strong className="clamp-1">{content.title}</strong>
          <small className="clamp-1">{content.author}{content.book?.is_adult ? ' · 18+' : ''}</small>
        </div>
        <span className="reader-tb-badge">{isPdf ? `Page ${pdfPage} / ${totalPages}` : `${Math.round(progressPercent)}%`}</span>
        <button className="reader-tb-btn" title="Bookmark this spot" aria-label="Add bookmark" onClick={addBookmarkHere}><BookmarkPlus size={18} /></button>
        <button className="reader-tb-btn" title="Table of contents" aria-label="Table of contents" onClick={() => setPanel(panel === 'toc' ? null : 'toc')}><ListTree size={18} /></button>
        <button className="reader-tb-btn" title="Search inside book" aria-label="Search inside book" onClick={() => setPanel(panel === 'search' ? null : 'search')}><Search size={18} /></button>
        <button className="reader-tb-btn" title="Journal: bookmarks, highlights, notes" aria-label="Journal" onClick={() => setPanel(panel === 'journal' ? null : 'journal')}><NotebookPen size={18} /></button>
        <button className="reader-tb-btn" title="AI book assistant" aria-label="AI book assistant" onClick={() => setPanel(panel === 'ai' ? null : 'ai')}><Sparkles size={18} /></button>
        <button className="reader-tb-btn" title="Reading settings" aria-label="Reading settings" onClick={() => setSettingsOpen((v) => !v)}><Settings2 size={18} /></button>
        {settingsOpen && (
          <div className="reader-settings" role="dialog" aria-label="Reading settings">
            <div className="reader-settings-row">
              <span>Theme</span>
              <div className="row" style={{ gap: '.3rem' }}>
                {(['light', 'sepia', 'dark'] as const).map((t) => (
                  <button key={t} className={`btn btn-sm ${settings.theme === t ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setSettings((s) => ({ ...s, theme: t }))}>{t[0].toUpperCase() + t.slice(1)}</button>
                ))}
              </div>
            </div>
            <div className="reader-settings-row">
              <span>Text size</span>
              <div className="row" style={{ gap: '.3rem' }}>
                <button className="btn btn-ghost btn-sm" aria-label="Smaller text" onClick={() => setSettings((s) => ({ ...s, fontSize: clamp(s.fontSize - 1, 14, 30) }))}><Minus size={14} /></button>
                <span style={{ minWidth: 34, textAlign: 'center' }}>{settings.fontSize}px</span>
                <button className="btn btn-ghost btn-sm" aria-label="Larger text" onClick={() => setSettings((s) => ({ ...s, fontSize: clamp(s.fontSize + 1, 14, 30) }))}><Plus size={14} /></button>
              </div>
            </div>
            <div className="reader-settings-row">
              <span>Font</span>
              <div className="row" style={{ gap: '.3rem' }}>
                <button className={`btn btn-sm ${settings.fontFamily === 'serif' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setSettings((s) => ({ ...s, fontFamily: 'serif' }))}>Serif</button>
                <button className={`btn btn-sm ${settings.fontFamily === 'sans' ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setSettings((s) => ({ ...s, fontFamily: 'sans' }))}>Sans</button>
              </div>
            </div>
            <div className="reader-settings-row">
              <span>Line spacing</span>
              <div className="row" style={{ gap: '.3rem' }}>
                {[1.5, 1.8, 2.1].map((lh) => (
                  <button key={lh} className={`btn btn-sm ${settings.lineHeight === lh ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setSettings((s) => ({ ...s, lineHeight: lh }))}>{lh === 1.5 ? 'Tight' : lh === 1.8 ? 'Normal' : 'Wide'}</button>
                ))}
              </div>
            </div>
            <button className="btn btn-ghost btn-sm btn-block" onClick={() => setSettingsOpen(false)}>Close</button>
          </div>
        )}
      </header>

      <div className="reader-progress-track" aria-hidden="true"><div className="reader-progress-fill" style={{ width: `${clamp(progressPercent, 0, 100)}%` }} /></div>

      <main className="reader-main">
        {!isPdf && (
          <>
            <div className={`reader-book ${!chapter?.html ? '' : ''}`} style={{ lineHeight: settings.lineHeight }}>
              {chapter?.title && chapter.kind !== 'chapter' ? <h2 className="reader-chapter-title">{chapter.title}</h2> : null}
              <div
                ref={articleRef}
                className="reader-content"
                onMouseUp={onMouseUp}
                onTouchEnd={onMouseUp}
                dangerouslySetInnerHTML={{ __html: chapterHtml || '<p>This chapter has no readable text.</p>' }}
              />
            </div>
            <nav className="reader-chapter-nav" aria-label="Chapter navigation">
              <button className="btn btn-ghost btn-sm" disabled={chapterIndex <= 0} onClick={() => goChapter(chapterIndex - 1)}><ChevronLeft size={15} /> Previous</button>
              <span className="muted">{chapterIndex + 1} / {chapters.length}</span>
              <button className="btn btn-ghost btn-sm" disabled={chapterIndex >= chapters.length - 1} onClick={() => goChapter(chapterIndex + 1)}>Next <ChevronRight size={15} /></button>
            </nav>
          </>
        )}

        {isPdf && (
          <div className="pdf-reader">
            {pdfLoading && <div className="pdf-stage"><Loading label="Loading PDF pages…" /></div>}
            {pdfError && <ErrorNote message={pdfError} onRetry={() => setPdfError('')} />}
            {!pdfLoading && !pdfError && (
              <>
                <div className="pdf-stage" ref={stageRef}>
                  <canvas ref={pdfCanvasRef} className="pdf-canvas" aria-label={`PDF page ${pdfPage}`} />
                </div>
                <div className="pdf-pager">
                  <button className="btn btn-ghost btn-sm" disabled={pdfPage <= 1} onClick={() => goPage(pdfPage - 1)}><ChevronLeft size={15} /> Previous page</button>
                  <span className="muted">Page {pdfPage} of {totalPages}</span>
                  <button className="btn btn-ghost btn-sm" disabled={pdfPage >= totalPages} onClick={() => goPage(pdfPage + 1)}>Next page <ChevronRight size={15} /></button>
                </div>
                <div className="pdf-text-panel">
                  <div className="rec-eyebrow">Selectable page text · highlight, note or ask</div>
                  <div
                    ref={pdfTextRef}
                    className="pdf-page-text reader-content"
                    onMouseUp={onMouseUp}
                    style={{ lineHeight: settings.lineHeight }}
                    dangerouslySetInnerHTML={{ __html: '' }}
                  />
                  {!pdfPageText && <p className="muted" style={{ margin: 0 }}>This page has no extractable text (it may be a scanned image).</p>}
                </div>
              </>
            )}
          </div>
        )}
      </main>

      {selection && (
        <div className="selection-toolbar" style={{ left: selection.x, top: selection.y }} role="toolbar" aria-label="Selection actions">
          <button title="Highlight gold" aria-label="Highlight gold" onClick={() => addHighlight('gold')}><Highlighter size={16} color="#B98250" /></button>
          <button title="Highlight olive" aria-label="Highlight olive" onClick={() => addHighlight('olive')}><Highlighter size={16} color="#78916C" /></button>
          <button title="Highlight clay" aria-label="Highlight clay" onClick={() => addHighlight('clay')}><Highlighter size={16} color="#B96858" /></button>
          <span className="selection-sep" />
          <button title="Add note" aria-label="Add note" onClick={openNoteFromSelection}><StickyNote size={16} /></button>
          <button title="Explain with AI" aria-label="Explain with AI" onClick={() => openFromSelection('explain')}><Sparkles size={16} /></button>
          <button title="Ask about this" aria-label="Ask about this" onClick={() => openFromSelection('ask')}><MessageCircleQuestion size={16} /></button>
          <button title="Make flashcards" aria-label="Make flashcards" onClick={() => openFromSelection('flashcards')}><Bookmark size={16} /></button>
        </div>
      )}

      {panel && (
        <>
          <div className="reader-drawer-backdrop" onClick={() => setPanel(null)} />
          <aside className="reader-drawer" role="dialog" aria-label="Reader tools">
            <div className="reader-drawer-head">
              <strong>
                {panel === 'toc' ? 'Contents' : panel === 'search' ? 'Search in book' : panel === 'journal' ? 'Reading journal' : 'Book assistant'}
              </strong>
              <button className="icon-btn" aria-label="Close panel" onClick={() => setPanel(null)}><X size={18} /></button>
            </div>
            <div className="reader-drawer-body">
              {panel === 'toc' && (
                <div className="toc-list">
                  {chapters.length === 0 && <p className="muted">No chapters are available.</p>}
                  {chapters.map((c, i) => (
                    <button
                      key={c.id || i}
                      className={`toc-item ${i === (isPdf ? pdfPage - 1 : chapterIndex) ? 'active' : ''}`}
                      onClick={() => { if (isPdf) goPage(i + 1); else goChapter(i); setPanel(null) }}
                    >
                      <span className="toc-num">{isPdf ? c.page_number || i + 1 : i + 1}</span>
                      <span className="clamp-2">{c.title || `Chapter ${i + 1}`}</span>
                    </button>
                  ))}
                </div>
              )}

              {panel === 'search' && (
                <div className="stack-sm">
                  <form className="row" onSubmit={runSearch}>
                    <input className="input" style={{ flex: 1 }} value={searchQ} onChange={(e) => setSearchQ(e.target.value)} placeholder="Word or phrase…" aria-label="Search inside this book" />
                    <button className="btn btn-primary btn-sm" type="submit" disabled={searchBusy || searchQ.trim().length < 2}>{searchBusy ? '…' : 'Find'}</button>
                  </form>
                  {searchError && <ErrorNote message={searchError} />}
                  {searchResults && searchResults.length === 0 && <p className="muted">No matches found.</p>}
                  {searchResults && searchResults.length > 0 && (
                    <>
                      <small className="muted">{searchResults.length} match{searchResults.length === 1 ? '' : 'es'}</small>
                      {searchResults.map((h, i) => (
                        <button key={i} className="search-hit" onClick={() => jumpToHit(h)}>
                          <strong>{h.chapter_title}{h.page_number ? ` · page ${h.page_number}` : ''}</strong>
                          <span className="muted">{h.snippet}</span>
                        </button>
                      ))}
                    </>
                  )}
                </div>
              )}

              {panel === 'journal' && (
                <div className="stack-sm">
                  <div className="row" style={{ gap: '.3rem' }}>
                    {(['bookmarks', 'highlights', 'notes'] as const).map((t) => (
                      <button key={t} className={`btn btn-sm ${journalTab === t ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setJournalTab(t)}>
                        {t === 'bookmarks' ? `Bookmarks (${bookmarks.length})` : t === 'highlights' ? `Highlights (${highlights.length})` : `Notes (${notes.length})`}
                      </button>
                    ))}
                  </div>
                  {journalTab === 'bookmarks' && (
                    bookmarks.length === 0 ? <p className="muted">No bookmarks yet. Use the bookmark button in the top bar.</p> :
                      bookmarks.map((bm) => (
                        <div key={bm.id} className="journal-item">
                          <button className="journal-main" onClick={() => jumpToBookmark(bm)}>
                            <strong>{bm.label || (bm.page_number ? `Page ${bm.page_number}` : 'Bookmark')}</strong>
                            {bm.note && <span className="muted">{bm.note}</span>}
                          </button>
                          <button className="icon-btn" title="Delete bookmark" aria-label="Delete bookmark" onClick={() => removeBookmark(bm.id)}><Trash2 size={15} /></button>
                        </div>
                      ))
                  )}
                  {journalTab === 'highlights' && (
                    highlights.length === 0 ? <p className="muted">No highlights yet. Select text to highlight it.</p> :
                      highlights.map((h) => (
                        <div key={h.id} className="journal-item">
                          <button className="journal-main" onClick={() => jumpHighlight(h)}>
                            <span className={`hl-dot hl-dot-${h.color || 'gold'}`} />
                            <span className="muted">“{h.quote}”</span>
                          </button>
                          <button className="icon-btn" title="Delete highlight" aria-label="Delete highlight" onClick={() => removeHighlight(h.id)}><Trash2 size={15} /></button>
                        </div>
                      ))
                  )}
                  {journalTab === 'notes' && (
                    notes.length === 0 ? <p className="muted">No notes yet. Select text and choose the note button.</p> :
                      notes.map((n) => (
                        <div key={n.id} className="journal-item">
                          <div className="journal-main static">
                            {n.quote && <em className="muted">“{n.quote}”</em>}
                            <span>{n.content}</span>
                          </div>
                          <button className="icon-btn" title="Delete note" aria-label="Delete note" onClick={() => removeNote(n.id)}><Trash2 size={15} /></button>
                        </div>
                      ))
                  )}
                </div>
              )}

              {panel === 'ai' && (
                <div className="stack-sm">
                  <div className="ai-tool-tabs">
                    {([
                      ['ask', 'Ask'], ['summary', 'Summary'], ['explain', 'Explain'], ['discussion', 'Discussion'], ['flashcards', 'Flashcards'], ['quiz', 'Quiz'],
                    ] as const).map(([k, label]) => (
                      <button key={k} className={`btn btn-sm ${aiTool === k ? 'btn-primary' : 'btn-ghost'}`} onClick={() => { setAiTool(k); setAiResult(null); setAiError('') }}>{label}</button>
                    ))}
                  </div>
                  <label className="check">
                    <input type="checkbox" checked={aiScope} onChange={(e) => setAiScope(e.target.checked)} />
                    Limit to this {isPdf ? 'page' : 'chapter'}{chapter?.title && chapter.kind !== 'page' ? ` (${chapter.title})` : ''}
                  </label>

                  {aiTool === 'ask' && (
                    <>
                      <textarea className="input" rows={3} value={aiInput} onChange={(e) => setAiInput(e.target.value)} placeholder="Ask a question about this book. Answers cite real passages." />
                      <div className="row" style={{ gap: '.3rem' }}>
                        {([['ask', 'Ask'], ['explain', 'Analyse'], ['discussion', 'Think deeper']] as const).map(([m, label]) => (
                          <button key={m} className={`btn btn-sm ${aiAskMode === m ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setAiAskMode(m)}>{label}</button>
                        ))}
                        <button className="btn btn-primary btn-sm" disabled={aiBusy || !aiInput.trim()} onClick={() => runAi('ask')}>{aiBusy ? 'Thinking…' : 'Send'}</button>
                      </div>
                    </>
                  )}
                  {aiTool === 'summary' && (
                    <button className="btn btn-primary btn-sm" disabled={aiBusy} onClick={() => runAi('summary')}>{aiBusy ? 'Building summary…' : aiScope ? 'Summarise this chapter' : 'Summarise the whole book'}</button>
                  )}
                  {aiTool === 'explain' && (
                    <>
                      <textarea className="input" rows={3} value={aiPassage} onChange={(e) => setAiPassage(e.target.value)} placeholder="Select text above and choose Explain, or paste a passage here." />
                      <button className="btn btn-primary btn-sm" disabled={aiBusy || aiPassage.trim().length < 10} onClick={() => runAi('explain')}>{aiBusy ? 'Explaining…' : 'Explain this passage'}</button>
                    </>
                  )}
                  {aiTool === 'discussion' && (
                    <button className="btn btn-primary btn-sm" disabled={aiBusy} onClick={() => runAi('discussion')}>{aiBusy ? 'Thinking…' : 'Generate discussion questions'}</button>
                  )}
                  {aiTool === 'flashcards' && (
                    <>
                      <textarea className="input" rows={2} value={aiPassage} onChange={(e) => setAiPassage(e.target.value)} placeholder="Optional: paste a passage. Leave empty to use the current chapter or book." />
                      <button className="btn btn-primary btn-sm" disabled={aiBusy} onClick={() => runAi('flashcards')}>{aiBusy ? 'Creating cards…' : 'Make flashcards'}</button>
                    </>
                  )}
                  {aiTool === 'quiz' && (
                    <button className="btn btn-primary btn-sm" disabled={aiBusy} onClick={() => runAi('quiz')}>{aiBusy ? 'Creating quiz…' : 'Make a quiz'}</button>
                  )}

                  {aiError && <ErrorNote message={aiError} />}
                  {aiResult && (
                    <AiResult
                      tool={aiResultTool}
                      result={aiResult}
                      onJumpPage={isPdf ? (p) => { goPage(p); setPanel(null) } : undefined}
                    />
                  )}
                  {!aiResult && !aiBusy && !aiError && (
                    <p className="muted" style={{ fontSize: '.86rem' }}>
                      Answers use the book text when it is hosted. Summaries are labelled and kept separate from the author's words.
                      If the local AI model is offline, LearnSphere shows real passages from the book instead of invented text.
                    </p>
                  )}
                </div>
              )}
            </div>
          </aside>
        </>
      )}

      <Modal open={noteDraft.open} onClose={() => setNoteDraft({ open: false, quote: '', content: '' })} title="Add a note">
        <div className="stack-sm">
          {noteDraft.quote && <blockquote className="source-quote">{noteDraft.quote}</blockquote>}
          <textarea className="input" rows={5} value={noteDraft.content} onChange={(e) => setNoteDraft((d) => ({ ...d, content: e.target.value }))} placeholder="Write your note…" autoFocus />
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <button className="btn btn-ghost" onClick={() => setNoteDraft({ open: false, quote: '', content: '' })}>Cancel</button>
            <button className="btn btn-primary" disabled={!noteDraft.content.trim()} onClick={saveNote}>Save note</button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
