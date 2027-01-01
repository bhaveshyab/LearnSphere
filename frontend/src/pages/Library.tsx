import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, BookOpen, ClipboardPaste, FileText, Folder, FolderPlus, Globe, Link2, Plus, RefreshCw, Search, Trash2, Upload } from 'lucide-react'
import { api, errMsg } from '../api'
import { CourseCover, EmptyState, ErrorNote, Loading, Modal, ModeBadge, ProgressBar, fmtBytes, useToast } from '../ui'

const STATUS_BADGE: Record<string, string> = { ready: 'badge-ok', processing: 'badge-hybrid', uploaded: 'badge-hybrid', failed: 'badge-warn' }

export default function Library() {
  const nav = useNavigate()
  const { toast } = useToast()
  const [tab, setTab] = useState<'courses' | 'materials'>('courses')
  const [courses, setCourses] = useState<any[] | null>(null)
  const [docs, setDocs] = useState<any[] | null>(null)
  const [folders, setFolders] = useState<any[]>([])
  const [query, setQuery] = useState('')
  const [folderFilter, setFolderFilter] = useState('all')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const fileRef = useRef<HTMLInputElement | null>(null)
  const [modal, setModal] = useState<'paste' | 'url' | 'folder' | null>(null)
  const [pasteTitle, setPasteTitle] = useState('')
  const [pasteText, setPasteText] = useState('')
  const [url, setUrl] = useState('')
  const [urlTitle, setUrlTitle] = useState('')
  const [folderName, setFolderName] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [modalError, setModalError] = useState('')

  const loadCourses = useCallback(() => {
    api('/api/courses').then((d) => setCourses(d.courses)).catch((e) => setError(errMsg(e)))
  }, [])
  const loadDocs = useCallback(() => {
    api('/api/documents').then((d) => setDocs(d.documents)).catch((e) => setError(errMsg(e)))
  }, [])
  const loadFolders = useCallback(() => {
    api('/api/folders').then(setFolders).catch(() => undefined)
  }, [])

  useEffect(() => {
    loadCourses(); loadDocs(); loadFolders()
  }, [loadCourses, loadDocs, loadFolders])

  const anyProcessing = (docs || []).some((d) => d.status === 'processing' || d.status === 'uploaded')
  useEffect(() => {
    if (!anyProcessing) return
    const t = setInterval(loadDocs, 1800)
    return () => clearInterval(t)
  }, [anyProcessing, loadDocs])

  const uploadFiles = async (files: FileList | File[]) => {
    const list = Array.from(files)
    if (!list.length) return
    setBusy(true)
    let ok = 0
    for (const file of list) {
      const form = new FormData()
      form.append('file', file)
      try {
        await api('/api/documents/upload', { method: 'POST', form })
        ok++
      } catch (e) {
        toast(`${file.name}: ${errMsg(e)}`, 'error')
      }
    }
    if (ok) toast(`${ok} file${ok === 1 ? '' : 's'} uploaded. Processing started.`)
    setBusy(false)
    loadDocs()
  }

  const submitPaste = async () => {
    setModalError('')
    if (pasteTitle.trim().length < 2) return setModalError('Add a title with at least 2 characters.')
    if (pasteText.trim().length < 20) return setModalError('Paste at least 20 characters of notes.')
    setBusy(true)
    try {
      await api('/api/documents/paste', { method: 'POST', body: { title: pasteTitle.trim(), text: pasteText } })
      toast('Notes saved. Processing started.')
      setModal(null); setPasteTitle(''); setPasteText('')
      loadDocs()
    } catch (e) { setModalError(errMsg(e)) } finally { setBusy(false) }
  }

  const submitUrl = async () => {
    setModalError('')
    if (!/^https?:\/\//i.test(url.trim())) return setModalError('Enter a full http(s) URL.')
    setBusy(true)
    try {
      await api('/api/documents/url', { method: 'POST', body: { url: url.trim(), title: urlTitle.trim() || undefined } })
      toast('Link added. Processing started.')
      setModal(null); setUrl(''); setUrlTitle('')
      loadDocs()
    } catch (e) { setModalError(errMsg(e)) } finally { setBusy(false) }
  }

  const submitFolder = async () => {
    setModalError('')
    if (!folderName.trim()) return setModalError('Enter a folder name.')
    setBusy(true)
    try {
      await api('/api/folders', { method: 'POST', body: { name: folderName.trim() } })
      toast('Folder created.')
      setModal(null); setFolderName('')
      loadFolders()
    } catch (e) { setModalError(errMsg(e)) } finally { setBusy(false) }
  }

  const reprocess = async (id: string) => {
    try {
      await api(`/api/documents/${id}/reprocess`, { method: 'POST' })
      toast('Reprocessing started.')
      loadDocs()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const deleteDoc = async (doc: any) => {
    if (!confirm(`Delete "${doc.title}"? Its extracted passages will be removed. Courses made from it stay.`)) return
    try {
      await api(`/api/documents/${doc.id}`, { method: 'DELETE' })
      toast('Document deleted.')
      setSelected((s) => s.filter((x) => x !== doc.id))
      loadDocs()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const moveDoc = async (id: string, folderId: string) => {
    try {
      await api(`/api/documents/${id}`, { method: 'PATCH', body: { folder_id: folderId || null } })
      loadDocs(); loadFolders()
      toast('Folder updated.')
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const deleteFolder = async (f: any) => {
    if (!confirm(`Delete folder "${f.name}"? Its documents stay in your library.`)) return
    try {
      await api(`/api/folders/${f.id}`, { method: 'DELETE' })
      if (folderFilter === f.id) setFolderFilter('all')
      loadDocs(); loadFolders()
    } catch (e) { toast(errMsg(e), 'error') }
  }

  const filteredCourses = (courses || []).filter((c) => !query.trim() || `${c.title} ${c.description} ${c.category}`.toLowerCase().includes(query.trim().toLowerCase()))
  const filteredDocs = (docs || []).filter((d) => {
    if (folderFilter === 'none' && d.folder_id) return false
    if (folderFilter !== 'all' && folderFilter !== 'none' && d.folder_id !== folderFilter) return false
    if (query.trim() && !`${d.title} ${d.original_name}`.toLowerCase().includes(query.trim().toLowerCase())) return false
    return true
  })
  const readyDocs = (docs || []).filter((d) => d.status === 'ready')

  return (
    <div>
      <div className="page-head">
        <div>
          <h1>Your library</h1>
          <p>Your courses and the source material behind them.</p>
        </div>
        <div className="page-head-actions">
          <button className="btn btn-outline" onClick={() => { setModalError(''); setModal('folder') }}><FolderPlus size={17} /> New folder</button>
          <button className="btn btn-primary" onClick={() => fileRef.current?.click()} disabled={busy}><Upload size={17} /> {busy ? 'Uploading…' : 'Add material'}</button>
          <input ref={fileRef} type="file" hidden multiple accept=".pdf,.epub,.docx,.txt,.md" onChange={(e) => { if (e.target.files) uploadFiles(e.target.files); e.target.value = '' }} />
        </div>
      </div>

      <div className="row-between" style={{ marginBottom: '1rem' }}>
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === 'courses'} className={`tab ${tab === 'courses' ? 'active' : ''}`} onClick={() => setTab('courses')}>Courses {courses ? `(${courses.length})` : ''}</button>
          <button role="tab" aria-selected={tab === 'materials'} className={`tab ${tab === 'materials' ? 'active' : ''}`} onClick={() => setTab('materials')}>Materials {docs ? `(${docs.length})` : ''}</button>
        </div>
        <div className="input-row" style={{ flex: '1', maxWidth: 360 }}>
          <input className="input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search your library…" aria-label="Search library" />
        </div>
      </div>

      {error && <ErrorNote message={error} onRetry={() => { setError(''); loadCourses(); loadDocs() }} />}

      {tab === 'courses' && (
        <>
          {!courses ? <Loading /> : filteredCourses.length === 0 ? (
            <EmptyState icon={<BookOpen size={40} />} title={courses.length ? 'No courses match your search' : 'No courses yet'}
              text={courses.length ? 'Try a different search.' : 'Add a PDF, notes or a link, then turn it into a cited course.'}
              action={<Link to="/create" className="btn btn-primary"><Plus size={17} /> Create a course</Link>} />
          ) : (
            <div className="course-grid">
              {filteredCourses.map((c) => (
                <Link key={c.id} to={`/courses/${c.id}`} className="course-card">
                  <CourseCover emoji={c.emoji} color={c.cover_color} title={c.title} size="md" />
                  <div className="course-card-body">
                    <h3 className="course-card-title clamp-2">{c.title}</h3>
                    <div className="row" style={{ gap: '.3rem' }}>
                      <ModeBadge mode={c.mode} />
                      {c.status === 'generating' && <span className="badge badge-hybrid">Generating {c.progress}%</span>}
                      {c.status === 'failed' && <span className="badge badge-warn">Failed</span>}
                      {c.status === 'published' && !c.is_public && <span className="badge badge-soft">Published</span>}
                      {c.is_public && <span className="badge badge-ok">Public</span>}
                      {c.is_curated && <span className="badge badge-curated">Curated</span>}
                    </div>
                    <div style={{ marginTop: '.35rem' }}>
                      <ProgressBar percent={c.progress_percent} />
                    </div>
                    <div className="course-card-meta">
                      <span>{c.total_lessons} lessons</span>
                      <span>·</span>
                      <span>{c.completed ? 'Completed' : `${c.completed_lessons} done`}</span>
                      {c.estimated_minutes > 0 && <><span>·</span><span>{c.estimated_minutes} min</span></>}
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </>
      )}

      {tab === 'materials' && (
        <>
          <div className="dropzone" style={{ marginBottom: '1rem' }}
            onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); if (e.dataTransfer.files?.length) uploadFiles(e.dataTransfer.files) }}
            onClick={() => fileRef.current?.click()} role="button" tabIndex={0}
            onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') fileRef.current?.click() }}>
            <div className="row" style={{ justifyContent: 'center', marginBottom: '.3rem' }}><Upload size={22} color="#6F4E37" /></div>
            <strong>{drag ? 'Drop files to upload' : 'Drop a file here, or click to choose'}</strong>
            <p className="muted" style={{ margin: '.2rem 0 .7rem' }}>PDF, EPUB, DOCX, TXT or Markdown · up to 30 MB</p>
            <div className="row" style={{ justifyContent: 'center' }} onClick={(e) => e.stopPropagation()}>
              <button className="btn btn-outline btn-sm" onClick={() => { setModalError(''); setModal('paste') }}><ClipboardPaste size={15} /> Paste notes</button>
              <button className="btn btn-outline btn-sm" onClick={() => { setModalError(''); setModal('url') }}><Link2 size={15} /> Web page or YouTube</button>
            </div>
          </div>

          <div className="cat-row">
            <button className={`pill ${folderFilter === 'all' ? 'active' : ''}`} onClick={() => setFolderFilter('all')}>All</button>
            <button className={`pill ${folderFilter === 'none' ? 'active' : ''}`} onClick={() => setFolderFilter('none')}>Unfiled</button>
            {folders.map((f) => (
              <span key={f.id} className="row" style={{ gap: '.2rem' }}>
                <button className={`pill ${folderFilter === f.id ? 'active' : ''}`} onClick={() => setFolderFilter(f.id)}><Folder size={13} style={{ verticalAlign: '-2px' }} /> {f.name} ({f.count})</button>
                <button className="icon-btn" style={{ width: 26, height: 26, fontSize: '.8rem' }} title={`Delete folder ${f.name}`} onClick={() => deleteFolder(f)}><Trash2 size={13} /></button>
              </span>
            ))}
          </div>

          {selected.length > 0 && (
            <div className="card card-pad-sm row-between" style={{ marginBottom: '.8rem', position: 'sticky', top: '.5rem', zIndex: 5 }}>
              <strong>{selected.length} selected</strong>
              <div className="row">
                <button className="btn btn-ghost btn-sm" onClick={() => setSelected([])}>Clear</button>
                <button className="btn btn-primary btn-sm" onClick={() => nav(`/create?docs=${selected.join(',')}`)} disabled={!selected.some((id) => readyDocs.some((d) => d.id === id))}><Plus size={15} /> Create course from selected</button>
              </div>
            </div>
          )}

          {!docs ? <Loading /> : filteredDocs.length === 0 ? (
            <EmptyState icon={<FileText size={40} />} title={docs.length ? 'No material matches this view' : 'No material yet'}
              text={docs.length ? 'Try another folder or search.' : 'Upload a PDF, paste notes, or add a web page or YouTube link.'} />
          ) : (
            <div className="stack-sm">
              {filteredDocs.map((d) => (
                <div key={d.id} className="doc-row">
                  <div className="doc-icon">{d.file_type?.slice(0, 4) || 'file'}</div>
                  <div style={{ flex: 1, minWidth: 160 }}>
                    <Link to={`/library/${d.id}`} style={{ fontWeight: 800, color: 'inherit' }}>{d.title}</Link>
                    <div className="muted" style={{ fontSize: '.8rem' }}>
                      {d.original_name && d.original_name !== d.title ? `${d.original_name} · ` : ''}{fmtBytes(d.size_bytes)}
                      {d.page_count ? ` · ${d.page_count} pages` : ''}{d.chunk_count ? ` · ${d.chunk_count} passages` : ''}
                    </div>
                    {d.status === 'processing' && <div style={{ maxWidth: 260, marginTop: '.3rem' }}><ProgressBar percent={d.progress || 0} tone="gold" /></div>}
                    {d.status === 'failed' && d.error && <div className="muted" style={{ color: '#8f4436', fontSize: '.82rem', marginTop: '.2rem' }}>{d.error}</div>}
                  </div>
                  <span className={`badge ${STATUS_BADGE[d.status] || 'badge-soft'}`}>{d.status === 'processing' ? `Processing ${d.progress || 0}%` : d.status}</span>
                  {d.status === 'ready' && (
                    <label className="check" title="Select for a new course" style={{ fontSize: '.8rem' }}>
                      <input type="checkbox" checked={selected.includes(d.id)} onChange={(e) => setSelected(e.target.checked ? [...selected, d.id] : selected.filter((x) => x !== d.id))} /> Select
                    </label>
                  )}
                  <select className="input" style={{ width: 'auto', padding: '.3rem .5rem', fontSize: '.8rem' }} value={d.folder_id || ''} onChange={(e) => moveDoc(d.id, e.target.value)} aria-label={`Folder for ${d.title}`}>
                    <option value="">Unfiled</option>
                    {folders.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
                  </select>
                  <button className="icon-btn" title="Reprocess" onClick={() => reprocess(d.id)} disabled={d.status === 'processing'}><RefreshCw size={16} /></button>
                  <button className="icon-btn" title="Delete" onClick={() => deleteDoc(d)} style={{ color: '#b96858' }}><Trash2 size={16} /></button>
                </div>
              ))}
            </div>
          )}
        </>
      )}

      <Modal open={modal === 'paste'} onClose={() => setModal(null)} title="Paste notes">
        {modalError && <div className="form-error">{modalError}</div>}
        <div className="field"><label htmlFor="paste-title">Title</label><input id="paste-title" className="input" value={pasteTitle} onChange={(e) => setPasteTitle(e.target.value)} placeholder="e.g. Cell biology lecture notes" maxLength={300} /></div>
        <div className="field"><label htmlFor="paste-text">Notes</label><textarea id="paste-text" className="input" style={{ minHeight: 180 }} value={pasteText} onChange={(e) => setPasteText(e.target.value)} placeholder="Paste at least 20 characters of study notes…" /></div>
        <button className="btn btn-primary btn-block" onClick={submitPaste} disabled={busy}>{busy ? 'Saving…' : 'Add notes'}</button>
      </Modal>

      <Modal open={modal === 'url'} onClose={() => setModal(null)} title="Add a web page or YouTube link">
        {modalError && <div className="form-error">{modalError}</div>}
        <div className="field"><label htmlFor="url-link">URL</label><input id="url-link" className="input" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" /></div>
        <div className="field"><label htmlFor="url-title">Title (optional)</label><input id="url-title" className="input" value={urlTitle} onChange={(e) => setUrlTitle(e.target.value)} placeholder="Leave empty to use the page title" maxLength={300} /></div>
        <p className="muted" style={{ fontSize: '.84rem' }}><Globe size={13} style={{ verticalAlign: '-2px' }} /> For YouTube, the app reads the public transcript. The video must have captions. Web pages read their main text.</p>
        <button className="btn btn-primary btn-block" onClick={submitUrl} disabled={busy}>{busy ? 'Adding…' : 'Add link'}</button>
      </Modal>

      <Modal open={modal === 'folder'} onClose={() => setModal(null)} title="New folder">
        {modalError && <div className="form-error">{modalError}</div>}
        <div className="field"><label htmlFor="folder-name">Folder name</label><input id="folder-name" className="input" value={folderName} onChange={(e) => setFolderName(e.target.value)} placeholder="e.g. Semester 1" maxLength={100} /></div>
        <button className="btn btn-primary btn-block" onClick={submitFolder} disabled={busy}>Create folder</button>
      </Modal>
    </div>
  )
}

export function DocumentDetail() {
  const { id } = useParams()
  const nav = useNavigate()
  const { toast } = useToast()
  const [doc, setDoc] = useState<any | null>(null)
  const [chunks, setChunks] = useState<any | null>(null)
  const [error, setError] = useState('')
  const [title, setTitle] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    if (!id) return
    api(`/api/documents/${id}`).then((d) => { setDoc(d); setTitle(d.title) }).catch((e) => setError(errMsg(e)))
    api(`/api/documents/${id}/chunks?limit=50`).then(setChunks).catch(() => undefined)
  }, [id])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!doc || (doc.status !== 'processing' && doc.status !== 'uploaded')) return
    const t = setInterval(load, 1800)
    return () => clearInterval(t)
  }, [doc, load])

  if (error) return <div><Link to="/library" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Library</Link><ErrorNote message={error} onRetry={() => { setError(''); load() }} /></div>
  if (!doc) return <Loading />

  const saveTitle = async () => {
    if (title.trim() === doc.title || !title.trim()) return
    setBusy(true)
    try {
      const d = await api(`/api/documents/${id}`, { method: 'PATCH', body: { title: title.trim() } })
      setDoc({ ...doc, title: d.title }); toast('Title saved.')
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusy(false) }
  }
  const reprocess = async () => {
    try {
      await api(`/api/documents/${id}/reprocess`, { method: 'POST' })
      toast('Reprocessing started.'); load()
    } catch (e) { toast(errMsg(e), 'error') }
  }
  const remove = async () => {
    if (!confirm(`Delete "${doc.title}"? Its extracted passages will be removed.`)) return
    try {
      await api(`/api/documents/${id}`, { method: 'DELETE' })
      toast('Document deleted.'); nav('/library')
    } catch (e) { toast(errMsg(e), 'error') }
  }

  return (
    <div className="stack">
      <div>
        <Link to="/library" className="btn btn-ghost btn-sm"><ArrowLeft size={16} /> Library</Link>
      </div>
      <div className="page-head" style={{ marginBottom: 0 }}>
        <div style={{ flex: 1, minWidth: 240 }}>
          <div className="row" style={{ marginBottom: '.35rem' }}>
            <span className="badge badge-soft">{doc.file_type}</span>
            <span className={`badge ${STATUS_BADGE[doc.status] || 'badge-soft'}`}>{doc.status === 'processing' ? `Processing ${doc.progress || 0}%` : doc.status}</span>
            {doc.folder_name && <span className="badge badge-soft">{doc.folder_name}</span>}
          </div>
          <input className="input" value={title} onChange={(e) => setTitle(e.target.value)} onBlur={saveTitle} maxLength={300} aria-label="Document title" style={{ fontSize: '1.2rem', fontWeight: 800, maxWidth: 560 }} />
          <p className="muted" style={{ marginTop: '.4rem' }}>
            {doc.original_name} · {fmtBytes(doc.size_bytes)} · {doc.char_count?.toLocaleString()} characters · {doc.chunk_count} passages{doc.page_count ? ` · ${doc.page_count} pages` : ''}
          </p>
        </div>
        <div className="page-head-actions">
          {doc.status === 'ready' && <button className="btn btn-primary" onClick={() => nav(`/create?docs=${doc.id}`)}><BookOpen size={17} /> Create course</button>}
          <button className="btn btn-outline" onClick={reprocess} disabled={doc.status === 'processing'}><RefreshCw size={16} /> Reprocess</button>
          <button className="btn btn-danger" onClick={remove}><Trash2 size={16} /> Delete</button>
        </div>
      </div>

      {doc.status === 'failed' && <div className="notice notice-clay">Processing failed: {doc.error || 'Unknown error.'} Try Reprocess, or check the file and upload it again.</div>}
      {doc.status === 'processing' && <div className="card"><strong>Processing… {doc.progress || 0}%</strong><div style={{ marginTop: '.5rem' }}><ProgressBar percent={doc.progress || 0} tone="gold" /></div><p className="muted" style={{ margin: '.5rem 0 0' }}>The app is extracting text and splitting it into source passages. This page updates automatically.</p></div>}
      {doc.status === 'uploaded' && <div className="notice">Waiting in the processing queue…</div>}

      {doc.preview && (
        <div className="card">
          <h3>Text preview</h3>
          <p style={{ whiteSpace: 'pre-wrap', maxHeight: 320, overflowY: 'auto', margin: 0, fontSize: '.94rem' }}>{doc.preview}{doc.preview.length >= 4000 ? '…' : ''}</p>
        </div>
      )}

      {chunks && chunks.chunks?.length > 0 && (
        <div className="card">
          <div className="row-between"><h3 style={{ margin: 0 }}>Source passages</h3><small className="muted">Showing {chunks.chunks.length} of {chunks.total}</small></div>
          <div className="stack-sm" style={{ marginTop: '.7rem' }}>
            {chunks.chunks.map((c: any) => (
              <details key={c.id} style={{ background: 'var(--bg)', borderRadius: 12, padding: '.55rem .8rem' }}>
                <summary style={{ cursor: 'pointer', fontWeight: 700, fontSize: '.88rem' }}>{c.label || `Passage ${c.chunk_index + 1}`}{c.page_number ? ` · page ${c.page_number}` : ''}</summary>
                <p style={{ whiteSpace: 'pre-wrap', margin: '.5rem 0 0', fontSize: '.9rem' }}>{c.content}</p>
              </details>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
