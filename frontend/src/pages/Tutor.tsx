import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Mic, MicOff, Plus, Send, Sparkles, Trash2 } from 'lucide-react'
import { api, errMsg } from '../api'
import { listen, sttSupported } from '../speech'
import { CitationChips, EmptyState, ErrorNote, Loading, Lumi, ModeBadge, timeAgo, useToast } from '../ui'

const MODES = [
  { id: 'standard', label: 'Standard', hint: 'Clear explanation' },
  { id: 'simple', label: 'Simple', hint: 'Like a curious beginner' },
  { id: 'advanced', label: 'Advanced', hint: 'Go deeper' },
  { id: 'example', label: 'Examples', hint: 'Learn through examples' },
  { id: 'compare', label: 'Compare', hint: 'Side by side' },
  { id: 'practice', label: 'Quiz coach', hint: 'Practice questions' },
  { id: 'summarize', label: 'Summarize', hint: 'Key takeaways' },
  { id: 'term', label: 'Define term', hint: 'Plain definition' },
]

function mkAssistant(m: any) {
  return {
    id: m.id, role: 'assistant', content: m.content, citations: m.citations || [], mode: m.mode,
    notice: m.mode === 'extractive' ? 'The AI model was not available, so LearnSphere shows the most relevant source passages instead of an invented answer.' : '',
  }
}

export default function Tutor() {
  const [params, setParams] = useSearchParams()
  const { toast } = useToast()
  const [convs, setConvs] = useState<any[] | null>(null)
  const [activeId, setActiveId] = useState<string>(params.get('c') || '')
  const [messages, setMessages] = useState<any[]>([])
  const [activeConv, setActiveConv] = useState<any | null>(null)
  const [courses, setCourses] = useState<any[]>([])
  const [docs, setDocs] = useState<any[]>([])
  const [loadingConv, setLoadingConv] = useState(false)
  const [error, setError] = useState('')
  const [input, setInput] = useState('')
  const [mode, setMode] = useState('standard')
  const [sending, setSending] = useState(false)
  const [listening, setListening] = useState(false)
  const stopListenRef = useRef<(() => void) | null>(null)
  const [newOpen, setNewOpen] = useState(false)
  const [scope, setScope] = useState('general')
  const [scopeId, setScopeId] = useState('')
  const [creating, setCreating] = useState(false)
  const endRef = useRef<HTMLDivElement | null>(null)

  const loadConvs = useCallback(() => {
    api('/api/tutor/conversations').then((d) => setConvs(d.conversations)).catch((e) => setError(errMsg(e)))
  }, [])

  useEffect(() => {
    loadConvs()
    api('/api/courses').then((d) => setCourses(d.courses.filter((c: any) => c.status === 'published' || c.status === 'draft'))).catch(() => undefined)
    api('/api/documents').then((d) => setDocs(d.documents.filter((x: any) => x.status === 'ready'))).catch(() => undefined)
    return () => stopListenRef.current?.()
  }, [loadConvs])

  const openConv = useCallback(async (cid: string) => {
    if (!cid) { setActiveId(''); setMessages([]); setActiveConv(null); return }
    setActiveId(cid)
    setParams({ c: cid }, { replace: true })
    setLoadingConv(true)
    setError('')
    try {
      const data = await api(`/api/tutor/conversations/${cid}`)
      setActiveConv(data)
      setMessages(data.messages || [])
    } catch (e) {
      setError(errMsg(e)); setActiveConv(null); setMessages([])
    } finally { setLoadingConv(false) }
  }, [setParams])

  useEffect(() => {
    const c = params.get('c')
    if (c && c !== activeId) openConv(c)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'end' })
  }, [messages, sending])

  const createConv = async () => {
    setCreating(true)
    try {
      const body: any = {}
      if (scope === 'course' && scopeId) body.course_id = scopeId
      if (scope === 'document' && scopeId) body.document_id = scopeId
      if (scope !== 'general' && !scopeId) { toast('Choose which material to ask about.', 'error'); return }
      const conv = await api('/api/tutor/conversations', { method: 'POST', body })
      toast('New conversation started.')
      setNewOpen(false)
      await loadConvs()
      await openConv(conv.id)
    } catch (e) { toast(errMsg(e), 'error') } finally { setCreating(false) }
  }

  const deleteConv = async (conv: any) => {
    if (!confirm(`Delete conversation "${conv.title}"?`)) return
    try {
      await api(`/api/tutor/conversations/${conv.id}`, { method: 'DELETE' })
      loadConvs()
      if (activeId === conv.id) { setActiveId(''); setActiveConv(null); setMessages([]); setParams({}, { replace: true }) }
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const send = async (text?: string) => {
    const content = (text ?? input).trim()
    if (!content) return
    if (!activeId) { toast('Start a new conversation first.', 'error'); return }
    if (sending) return
    setInput('')
    setSending(true)
    const optimistic = { id: 'tmp-' + Date.now(), role: 'user', content, citations: [], mode }
    setMessages((m) => [...m, optimistic])
    try {
      const res = await api(`/api/tutor/conversations/${activeId}/messages`, { method: 'POST', body: { content, mode } })
      setMessages((m) => {
        const without = m.filter((x) => x.id !== optimistic.id)
        return [...without, { id: res.user_message.id, role: 'user', content: res.user_message.content, citations: [], mode: res.user_message.mode },
          { ...mkAssistant(res.message), notice: res.notice || (res.message.mode === 'extractive' ? 'The AI model was not available, so LearnSphere shows the most relevant source passages instead of an invented answer.' : '') }]
      })
      if (res.conversation) setActiveConv((c: any) => ({ ...(c || {}), ...res.conversation }))
      loadConvs()
    } catch (e) {
      setMessages((m) => m.filter((x) => x.id !== optimistic.id))
      setInput(content)
      toast(errMsg(e), 'error')
    } finally { setSending(false) }
  }

  const toggleVoice = () => {
    if (listening) { stopListenRef.current?.(); setListening(false); return }
    const stop = listen(
      (text) => { setListening(false); send(text) },
      (msg) => { setListening(false); toast(msg, 'error') },
      'en',
    )
    if (stop) { stopListenRef.current = stop; setListening(true) }
  }

  const quickPrompts = ActivePrompts(activeConv)

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Ask Lumi</h1>
          <p>The tutor answers from your material and shows the passages it used. When no AI model is ready, it shows real source passages instead of guessing.</p>
        </div>
        <div className="page-head-actions">
          <button className="btn btn-primary" onClick={() => { setNewOpen(true); setScope('general'); setScopeId('') }}><Plus size={17} /> New conversation</button>
        </div>
      </div>

      {error && <ErrorNote message={error} />}

      <div className="tutor-layout">
        <aside className="card">
          <h3>Conversations</h3>
          {convs === null ? <Loading label="Loading…" /> : convs.length === 0 ? <p className="muted" style={{ fontSize: '.86rem' }}>No conversations yet.</p> : (
            <div className="conv-list">
              {convs.map((c) => (
                <div key={c.id} className="row" style={{ gap: '.2rem' }}>
                  <button className={`conv-item ${activeId === c.id ? 'active' : ''}`} onClick={() => openConv(c.id)} title={c.title}>
                    <span>{c.title}</span>
                  </button>
                  <button className="icon-btn" style={{ width: 28, height: 28, fontSize: '.8rem' }} onClick={() => deleteConv(c)} aria-label={`Delete ${c.title}`}><Trash2 size={14} /></button>
                </div>
              ))}
            </div>
          )}
        </aside>

        <section className="card">
          {!activeId ? (
            <EmptyState icon={<Lumi size={110} mood="happy" />} title="Ask about your material"
              text="Start a conversation about one of your courses, one document, or any study topic. Lumi cites the passages it uses."
              action={<div className="row" style={{ justifyContent: 'center' }}><button className="btn btn-primary" onClick={() => setNewOpen(true)}><Plus size={16} /> New conversation</button><button className="btn btn-outline" onClick={() => { setScope('course'); setNewOpen(true) }}><Sparkles size={16} /> Ask about a course</button></div>} />
          ) : loadingConv ? <Loading label="Opening conversation…" /> : (
            <div className="chat-box">
              <div className="row-between" style={{ marginBottom: '.5rem' }}>
                <div>
                  <strong>{activeConv?.title || 'Conversation'}</strong>
                  <div className="muted" style={{ fontSize: '.8rem' }}>
                    {activeConv?.course_title ? `Asking about course: ${activeConv.course_title}` : activeConv?.document_title ? `Asking about document: ${activeConv.document_title}` : 'General study questions (uses all your ready material when relevant)'}
                  </div>
                </div>
                {activeConv?.created_at && <small className="muted">{timeAgo(activeConv.updated_at || activeConv.created_at)}</small>}
              </div>

              <div className="chat-messages" aria-live="polite">
                {messages.length === 0 && (
                  <div className="stack-sm">
                    <div className="msg msg-assistant">
                      Hi! I'm Lumi. Ask me anything about this material. I will tell you when an answer comes from your sources and when it is general guidance.
                    </div>
                    <div className="prompt-chips">
                      {quickPrompts.map((p) => <button key={p} className="pill" onClick={() => send(p)}>{p}</button>)}
                    </div>
                  </div>
                )}
                {messages.map((m) => (
                  <div key={m.id} className={`msg ${m.role === 'user' ? 'msg-user' : 'msg-assistant'}`}>
                    <div style={{ whiteSpace: 'pre-wrap' }}>{m.content}</div>
                    {m.role === 'assistant' && (
                      <div className="msg-meta">
                        {m.mode && <ModeBadge mode={m.mode === 'ai_general' ? 'ai' : m.mode === 'ai' ? 'ai' : m.mode} />}
                        {m.citations?.length > 0 && <CitationChips citations={m.citations} />}
                      </div>
                    )}
                  </div>
                ))}
                {sending && (
                  <div className="msg msg-assistant row"><span className="spinner spinner-sm" /> <small>Lumi is looking in your material…</small></div>
                )}
                <div ref={endRef} />
              </div>

              <div className="prompt-chips">
                {quickPrompts.map((p) => <button key={p} className="pill" onClick={() => send(p)} disabled={sending}>{p}</button>)}
              </div>
              <div className="chat-input-row">
                <select className="input" style={{ width: 'auto', maxWidth: 140 }} value={mode} onChange={(e) => setMode(e.target.value)} aria-label="Answer style">
                  {MODES.map((m) => <option key={m.id} value={m.id} title={m.hint}>{m.label}</option>)}
                </select>
                <textarea className="input" value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask a question…" aria-label="Your question"
                  onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} />
                <button className="btn btn-outline" onClick={toggleVoice} disabled={!sttSupported()} title={sttSupported() ? 'Ask by voice' : 'Voice input is not supported in this browser'} aria-label="Ask by voice">
                  {listening ? <MicOff size={17} /> : <Mic size={17} />}
                </button>
                <button className="btn btn-primary" onClick={() => send()} disabled={sending || !input.trim()} aria-label="Send"><Send size={17} /></button>
              </div>
              {!sttSupported() && <small className="muted">Voice input works in Chrome and Edge. You can still type.</small>}
            </div>
          )}
        </section>
      </div>

      {newOpen && (
        <div className="modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setNewOpen(false) }}>
          <div className="modal" role="dialog" aria-modal="true" aria-label="New conversation">
            <div className="modal-head"><h3>New conversation</h3><button className="icon-btn" onClick={() => setNewOpen(false)} aria-label="Close">×</button></div>
            <div className="modal-body">
              <div className="field">
                <label htmlFor="t-scope">What do you want to ask about?</label>
                <select id="t-scope" className="input" value={scope} onChange={(e) => { setScope(e.target.value); setScopeId('') }}>
                  <option value="general">General study questions</option>
                  <option value="course">One of my courses</option>
                  <option value="document">One of my documents</option>
                </select>
              </div>
              {scope === 'course' && (
                <div className="field">
                  <label htmlFor="t-course">Course</label>
                  <select id="t-course" className="input" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
                    <option value="">Choose a course…</option>
                    {courses.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
                  </select>
                  {courses.length === 0 && <small>You have no courses yet. Create one or use a document.</small>}
                </div>
              )}
              {scope === 'document' && (
                <div className="field">
                  <label htmlFor="t-doc">Document</label>
                  <select id="t-doc" className="input" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
                    <option value="">Choose a document…</option>
                    {docs.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
                  </select>
                  {docs.length === 0 && <small>You have no ready documents yet. Add material in Library.</small>}
                </div>
              )}
              <p className="muted" style={{ fontSize: '.84rem' }}>Your personal notes are never sent to an AI model by the tutor. Only the passages relevant to your question are used as evidence.</p>
              <button className="btn btn-primary btn-block" onClick={createConv} disabled={creating}>{creating ? 'Starting…' : 'Start conversation'}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

function ActivePrompts(conv: any | null): string[] {
  if (!conv) return []
  return ['Explain the main idea simply', 'Give me a real-world example', 'What should I review first?', 'Summarize the key points']
}
