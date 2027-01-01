import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { BookPlus, Check, RefreshCw, ShieldCheck, Trash2, Upload } from 'lucide-react'
import { api, errMsg } from '../../api'
import { EmptyState, ErrorNote, Loading, Modal, useToast } from '../../ui'
import { BookCover } from './shared'

type AdminStatus = { is_admin: boolean; claim_available: boolean; admin_emails_configured: boolean; message: string }

const EMPTY_UPLOAD = {
  title: '', author: '', description: '', category: 'classics', publication_year: '', page_count: '', language: 'en',
  rights_basis: '', rights_confirmed: false, tags: '', content_warnings: '', is_adult: false, is_staff_pick: false,
  is_bestseller: false, is_hidden_gem: false, is_published: true,
}

export default function BookAdmin() {
  const { toast } = useToast()
  const [status, setStatus] = useState<AdminStatus | null>(null)
  const [books, setBooks] = useState<any[]>([])
  const [cats, setCats] = useState<any[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [claimBusy, setClaimBusy] = useState(false)

  const [upload, setUpload] = useState({ ...EMPTY_UPLOAD })
  const [file, setFile] = useState<File | null>(null)
  const [cover, setCover] = useState<File | null>(null)
  const [uploadBusy, setUploadBusy] = useState(false)

  const [metaOpen, setMetaOpen] = useState(false)
  const [meta, setMeta] = useState({ title: '', author: '', description: '', category: 'classics', publication_year: '', page_count: '', language: 'en', cover_url: '', borrow_url: '', purchase_url: '', source_url: '', tags: '', content_warnings: '', is_adult: false, is_staff_pick: false, is_bestseller: false, is_hidden_gem: false })
  const [metaBusy, setMetaBusy] = useState(false)

  const [editBook, setEditBook] = useState<any | null>(null)
  const [edit, setEdit] = useState<any>({})
  const [editBusy, setEditBusy] = useState(false)
  const [busyId, setBusyId] = useState('')

  const load = useCallback(async () => {
    setError('')
    setLoading(true)
    try {
      const s = await api('/api/books/admin/status')
      setStatus(s)
      if (s.is_admin) {
        const [list, c] = await Promise.all([api('/api/books/admin/books'), api('/api/books/categories')])
        setBooks(list.books || [])
        setCats(c.categories || [])
      }
    } catch (e) { setError(errMsg(e)) } finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])

  const claim = async () => {
    setClaimBusy(true)
    try {
      const s = await api('/api/books/admin/claim', { method: 'POST' })
      setStatus(s)
      toast('Admin access claimed.')
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setClaimBusy(false) }
  }

  const onUpload = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!file) { toast('Choose an EPUB, PDF or TXT file.', 'error'); return }
    if (!upload.rights_confirmed) { toast('Confirm that LearnSphere has the rights to host this book.', 'error'); return }
    setUploadBusy(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      if (cover) fd.append('cover', cover)
      const fields: (keyof typeof upload)[] = ['title', 'author', 'description', 'category', 'publication_year', 'page_count', 'language', 'rights_basis', 'tags', 'content_warnings']
      fields.forEach((k) => fd.append(k, String(upload[k] ?? '')))
      const bools: (keyof typeof upload)[] = ['rights_confirmed', 'is_adult', 'is_staff_pick', 'is_bestseller', 'is_hidden_gem', 'is_published']
      bools.forEach((k) => fd.append(k, upload[k] ? 'true' : 'false'))
      const created = await api('/api/books/admin/books', { method: 'POST', form: fd })
      toast(`Uploaded “${created.title}” (${created.chapter_count} chapters).`)
      setUpload({ ...EMPTY_UPLOAD })
      setFile(null)
      setCover(null)
      ;(document.getElementById('admin-book-file') as HTMLInputElement | null)?.value && ((document.getElementById('admin-book-file') as HTMLInputElement).value = '')
      ;(document.getElementById('admin-book-cover') as HTMLInputElement | null)?.value && ((document.getElementById('admin-book-cover') as HTMLInputElement).value = '')
      load()
    } catch (err) { toast(errMsg(err), 'error') } finally { setUploadBusy(false) }
  }

  const onAddMeta = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!meta.title.trim() || !meta.author.trim()) { toast('Title and author are required.', 'error'); return }
    setMetaBusy(true)
    try {
      const body: any = {
        title: meta.title.trim(), author: meta.author.trim(), description: meta.description.trim(), category: meta.category,
        publication_year: meta.publication_year ? Number(meta.publication_year) : null,
        page_count: meta.page_count ? Number(meta.page_count) : 0, language: meta.language || 'en',
        cover_url: meta.cover_url.trim() || null, borrow_url: meta.borrow_url.trim() || null, purchase_url: meta.purchase_url.trim() || null,
        source_url: meta.source_url.trim() || null, rights: 'external',
        tags: meta.tags.split(',').map((t) => t.trim()).filter(Boolean),
        content_warnings: meta.content_warnings.split(',').map((t) => t.trim()).filter(Boolean),
        is_adult: meta.is_adult, is_staff_pick: meta.is_staff_pick, is_bestseller: meta.is_bestseller, is_hidden_gem: meta.is_hidden_gem,
      }
      const created = await api('/api/books/admin/books/metadata', { method: 'POST', body })
      toast(`Added metadata entry “${created.title}”.`)
      setMetaOpen(false)
      setMeta({ title: '', author: '', description: '', category: 'classics', publication_year: '', page_count: '', language: 'en', cover_url: '', borrow_url: '', purchase_url: '', source_url: '', tags: '', content_warnings: '', is_adult: false, is_staff_pick: false, is_bestseller: false, is_hidden_gem: false })
      load()
    } catch (err) { toast(errMsg(err), 'error') } finally { setMetaBusy(false) }
  }

  const openEdit = (b: any) => {
    setEditBook(b)
    setEdit({
      title: b.title, author: b.author, description: b.description || '', category: b.category,
      publication_year: b.publication_year || '', page_count: b.page_count || 0, language: b.language || 'en',
      is_adult: !!b.is_adult, is_staff_pick: !!b.is_staff_pick, is_bestseller: !!b.is_bestseller,
      is_hidden_gem: !!b.is_hidden_gem, is_published: !!b.is_published,
      tags: (b.tags || []).join(', '), content_warnings: (b.content_warnings || []).join(', '),
    })
  }

  const saveEdit = async () => {
    if (!editBook) return
    setEditBusy(true)
    try {
      const body: any = {
        title: edit.title, author: edit.author, description: edit.description, category: edit.category,
        publication_year: edit.publication_year ? Number(edit.publication_year) : null,
        page_count: Number(edit.page_count) || 0, language: edit.language || 'en',
        is_adult: edit.is_adult, is_staff_pick: edit.is_staff_pick, is_bestseller: edit.is_bestseller,
        is_hidden_gem: edit.is_hidden_gem, is_published: edit.is_published,
        tags: edit.tags.split(',').map((t: string) => t.trim()).filter(Boolean),
        content_warnings: edit.content_warnings.split(',').map((t: string) => t.trim()).filter(Boolean),
      }
      await api(`/api/books/admin/books/${editBook.id}`, { method: 'PATCH', body })
      toast('Book updated.')
      setEditBook(null)
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setEditBusy(false) }
  }

  const uploadCoverFor = async (b: any, f: File | null) => {
    if (!f) return
    setBusyId(b.id)
    try {
      const fd = new FormData()
      fd.append('cover', f)
      await api(`/api/books/admin/books/${b.id}/cover`, { method: 'POST', form: fd })
      toast('Cover updated.')
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusyId('') }
  }

  const reprocess = async (b: any) => {
    setBusyId(b.id)
    try {
      await api(`/api/books/admin/books/${b.id}/reprocess`, { method: 'POST' })
      toast(`Reprocessed “${b.title}”.`)
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusyId('') }
  }

  const removeBook = async (b: any) => {
    if (!window.confirm(`Delete “${b.title}” from the catalog? This also deletes its stored file.`)) return
    setBusyId(b.id)
    try {
      await api(`/api/books/admin/books/${b.id}`, { method: 'DELETE' })
      toast(`Deleted “${b.title}”.`)
      load()
    } catch (e) { toast(errMsg(e), 'error') } finally { setBusyId('') }
  }

  if (loading && !status) return <Loading label="Checking admin access…" />
  if (error && !status) return <div className="stack"><ErrorNote message={error} onRetry={load} /></div>
  if (!status) return null

  if (!status.is_admin) {
    return (
      <div className="stack">
        <div className="page-head">
          <div>
            <div className="rec-eyebrow">Book catalog</div>
            <h1><ShieldCheck size={24} style={{ verticalAlign: '-3px' }} /> Book admin</h1>
          </div>
        </div>
        <div className="card" style={{ textAlign: 'center', padding: '2rem 1rem' }}>
          <div className="empty-icon"><ShieldCheck size={30} /></div>
          <h3>Admin access is required</h3>
          <p className="muted" style={{ maxWidth: 520, margin: '0 auto 1rem' }}>{status.message}</p>
          {status.claim_available ? (
            <>
              <p className="muted" style={{ maxWidth: 520, margin: '0 auto 1rem', fontSize: '.86rem' }}>
                No admin exists yet. As the first signed-in user, you can claim admin access. Only do this on a private LearnSphere instance.
              </p>
              <button className="btn btn-primary" disabled={claimBusy} onClick={claim}>{claimBusy ? 'Claiming…' : 'Claim admin access'}</button>
            </>
          ) : (
            <Link to="/books" className="btn btn-ghost">Back to books</Link>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="stack">
      <div className="page-head">
        <div>
          <div className="rec-eyebrow">Book catalog</div>
          <h1><ShieldCheck size={24} style={{ verticalAlign: '-3px' }} /> Book admin</h1>
          <p className="muted">Manage the catalog and upload books that LearnSphere has the right to host. {books.length} book{books.length === 1 ? '' : 's'} in the catalog.</p>
        </div>
        <div className="row">
          <button className="btn btn-ghost btn-sm" onClick={() => setMetaOpen(true)}><BookPlus size={15} /> Add metadata-only book</button>
          <Link to="/books" className="btn btn-ghost btn-sm">View bookstore</Link>
        </div>
      </div>

      <div className="notice notice-clay">
        <strong>Rights rule.</strong> Upload only files you can legally host and distribute: public-domain texts, books with author or publisher permission, or licensed editions.
        For copyrighted books, add a metadata-only entry with official borrow or purchase links. Do not upload pirated files.
      </div>

      <section className="card">
        <h3><Upload size={18} style={{ verticalAlign: '-3px' }} /> Upload a licensed book (EPUB, PDF or TXT)</h3>
        <form className="admin-form" onSubmit={onUpload}>
          <div className="admin-form-grid">
            <label className="field"><span>File *</span><input id="admin-book-file" className="input" type="file" accept=".epub,.pdf,.txt,application/epub+zip,application/pdf,text/plain" onChange={(e) => setFile(e.target.files?.[0] || null)} required /></label>
            <label className="field"><span>Cover image (optional)</span><input id="admin-book-cover" className="input" type="file" accept="image/*" onChange={(e) => setCover(e.target.files?.[0] || null)} /></label>
            <label className="field"><span>Title *</span><input className="input" value={upload.title} onChange={(e) => setUpload({ ...upload, title: e.target.value })} required maxLength={320} /></label>
            <label className="field"><span>Author *</span><input className="input" value={upload.author} onChange={(e) => setUpload({ ...upload, author: e.target.value })} required maxLength={220} /></label>
            <label className="field"><span>Category *</span>
              <select className="input" value={upload.category} onChange={(e) => setUpload({ ...upload, category: e.target.value })}>
                {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}{c.adult ? ' (18+)' : ''}</option>)}
              </select>
            </label>
            <label className="field"><span>Language</span><input className="input" value={upload.language} onChange={(e) => setUpload({ ...upload, language: e.target.value })} maxLength={10} /></label>
            <label className="field"><span>Publication year</span><input className="input" type="number" value={upload.publication_year} onChange={(e) => setUpload({ ...upload, publication_year: e.target.value })} placeholder="e.g. 1925" /></label>
            <label className="field"><span>Page count</span><input className="input" type="number" min={0} value={upload.page_count} onChange={(e) => setUpload({ ...upload, page_count: e.target.value })} /></label>
            <label className="field"><span>Tags (comma separated)</span><input className="input" value={upload.tags} onChange={(e) => setUpload({ ...upload, tags: e.target.value })} placeholder="classic, adventure" /></label>
            <label className="field"><span>Content warnings (comma separated)</span><input className="input" value={upload.content_warnings} onChange={(e) => setUpload({ ...upload, content_warnings: e.target.value })} placeholder="violence, grief" /></label>
          </div>
          <label className="field"><span>Description</span><textarea className="input" rows={3} value={upload.description} onChange={(e) => setUpload({ ...upload, description: e.target.value })} maxLength={8000} /></label>
          <label className="field"><span>Rights basis * (why LearnSphere may host this file)</span><input className="input" value={upload.rights_basis} onChange={(e) => setUpload({ ...upload, rights_basis: e.target.value })} placeholder="e.g. Public domain in the US — Project Gutenberg text; author gave written permission" minLength={5} required /></label>
          <div className="row" style={{ flexWrap: 'wrap', gap: '.8rem' }}>
            <label className="check"><input type="checkbox" checked={upload.is_adult} onChange={(e) => setUpload({ ...upload, is_adult: e.target.checked })} /> Adult (18+) content</label>
            <label className="check"><input type="checkbox" checked={upload.is_staff_pick} onChange={(e) => setUpload({ ...upload, is_staff_pick: e.target.checked })} /> Staff pick</label>
            <label className="check"><input type="checkbox" checked={upload.is_bestseller} onChange={(e) => setUpload({ ...upload, is_bestseller: e.target.checked })} /> Bestseller</label>
            <label className="check"><input type="checkbox" checked={upload.is_hidden_gem} onChange={(e) => setUpload({ ...upload, is_hidden_gem: e.target.checked })} /> Hidden gem</label>
            <label className="check"><input type="checkbox" checked={upload.is_published} onChange={(e) => setUpload({ ...upload, is_published: e.target.checked })} /> Published</label>
          </div>
          <label className="check" style={{ marginTop: '.5rem' }}>
            <input type="checkbox" checked={upload.rights_confirmed} onChange={(e) => setUpload({ ...upload, rights_confirmed: e.target.checked })} />
            <strong>I confirm that LearnSphere has the legal right to host and distribute this file.</strong>
          </label>
          <button className="btn btn-primary" type="submit" disabled={uploadBusy || !upload.rights_confirmed || !file}>{uploadBusy ? 'Uploading and processing…' : 'Upload book'}</button>
        </form>
      </section>

      <section>
        <h3>Catalog books</h3>
        {books.length === 0 ? (
          <EmptyState icon="📚" title="No books in the catalog" text="Books seed automatically at first start, or upload a licensed book above." />
        ) : (
          <div className="admin-book-list">
            {books.map((b) => (
              <div key={b.id} className="admin-book-row">
                <div className="admin-book-cover"><BookCover book={b} size="xs" /></div>
                <div className="admin-book-info">
                  <div className="row" style={{ gap: '.4rem', flexWrap: 'wrap' }}>
                    <Link to={`/books/${b.id}`}><strong>{b.title}</strong></Link>
                    {b.is_adult && <span className="badge badge-clay">18+</span>}
                    {!b.is_published && <span className="badge badge-soft">Draft</span>}
                    <span className="badge badge-soft">{b.source}</span>
                    <span className="badge badge-soft">{b.format || 'none'} · {b.content_status}</span>
                    {b.chapter_count > 0 && <span className="badge badge-ok">{b.chapter_count} chapters</span>}
                  </div>
                  <small className="muted">{b.author} · {b.category_name} · {b.publication_year || 'year unknown'}</small>
                </div>
                <div className="row admin-book-actions" style={{ gap: '.3rem', flexWrap: 'wrap' }}>
                  <button className="btn btn-ghost btn-sm" onClick={() => openEdit(b)}>Edit</button>
                  <label className="btn btn-ghost btn-sm" title="Replace cover image">
                    Cover
                    <input type="file" accept="image/*" hidden onChange={(e) => uploadCoverFor(b, e.target.files?.[0] || null)} />
                  </label>
                  {b.can_read_in_app && <button className="btn btn-ghost btn-sm" disabled={busyId === b.id} onClick={() => reprocess(b)}><RefreshCw size={13} /> Reprocess</button>}
                  <button className="btn btn-ghost btn-sm" disabled={busyId === b.id} onClick={() => removeBook(b)}><Trash2 size={13} /> Delete</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <Modal open={metaOpen} onClose={() => setMetaOpen(false)} title="Add metadata-only book" wide>
        <form className="stack-sm" onSubmit={onAddMeta}>
          <p className="muted" style={{ margin: 0 }}>
            Use this for copyrighted books. LearnSphere stores metadata only and shows official borrow or purchase links. It does not host the full text.
          </p>
          <div className="admin-form-grid">
            <label className="field"><span>Title *</span><input className="input" value={meta.title} onChange={(e) => setMeta({ ...meta, title: e.target.value })} required /></label>
            <label className="field"><span>Author *</span><input className="input" value={meta.author} onChange={(e) => setMeta({ ...meta, author: e.target.value })} required /></label>
            <label className="field"><span>Category *</span>
              <select className="input" value={meta.category} onChange={(e) => setMeta({ ...meta, category: e.target.value })}>
                {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}{c.adult ? ' (18+)' : ''}</option>)}
              </select>
            </label>
            <label className="field"><span>Language</span><input className="input" value={meta.language} onChange={(e) => setMeta({ ...meta, language: e.target.value })} /></label>
            <label className="field"><span>Publication year</span><input className="input" type="number" value={meta.publication_year} onChange={(e) => setMeta({ ...meta, publication_year: e.target.value })} /></label>
            <label className="field"><span>Page count</span><input className="input" type="number" min={0} value={meta.page_count} onChange={(e) => setMeta({ ...meta, page_count: e.target.value })} /></label>
            <label className="field"><span>Cover URL</span><input className="input" value={meta.cover_url} onChange={(e) => setMeta({ ...meta, cover_url: e.target.value })} placeholder="https://…" /></label>
            <label className="field"><span>Borrow URL (official)</span><input className="input" value={meta.borrow_url} onChange={(e) => setMeta({ ...meta, borrow_url: e.target.value })} placeholder="https://openlibrary.org/…" /></label>
            <label className="field"><span>Purchase URL (official)</span><input className="input" value={meta.purchase_url} onChange={(e) => setMeta({ ...meta, purchase_url: e.target.value })} placeholder="https://bookshop.org/…" /></label>
            <label className="field"><span>Source URL (metadata source)</span><input className="input" value={meta.source_url} onChange={(e) => setMeta({ ...meta, source_url: e.target.value })} placeholder="https://openlibrary.org/works/…" /></label>
            <label className="field"><span>Tags</span><input className="input" value={meta.tags} onChange={(e) => setMeta({ ...meta, tags: e.target.value })} /></label>
            <label className="field"><span>Content warnings</span><input className="input" value={meta.content_warnings} onChange={(e) => setMeta({ ...meta, content_warnings: e.target.value })} /></label>
          </div>
          <label className="field"><span>Description</span><textarea className="input" rows={3} value={meta.description} onChange={(e) => setMeta({ ...meta, description: e.target.value })} /></label>
          <div className="row" style={{ flexWrap: 'wrap', gap: '.8rem' }}>
            <label className="check"><input type="checkbox" checked={meta.is_adult} onChange={(e) => setMeta({ ...meta, is_adult: e.target.checked })} /> Adult (18+)</label>
            <label className="check"><input type="checkbox" checked={meta.is_staff_pick} onChange={(e) => setMeta({ ...meta, is_staff_pick: e.target.checked })} /> Staff pick</label>
            <label className="check"><input type="checkbox" checked={meta.is_bestseller} onChange={(e) => setMeta({ ...meta, is_bestseller: e.target.checked })} /> Bestseller</label>
            <label className="check"><input type="checkbox" checked={meta.is_hidden_gem} onChange={(e) => setMeta({ ...meta, is_hidden_gem: e.target.checked })} /> Hidden gem</label>
          </div>
          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <button type="button" className="btn btn-ghost" onClick={() => setMetaOpen(false)}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={metaBusy}>{metaBusy ? 'Adding…' : 'Add book'}</button>
          </div>
        </form>
      </Modal>

      <Modal open={!!editBook} onClose={() => setEditBook(null)} title={`Edit: ${editBook?.title || ''}`} wide>
        {editBook && (
          <div className="stack-sm">
            <div className="admin-form-grid">
              <label className="field"><span>Title</span><input className="input" value={edit.title || ''} onChange={(e) => setEdit({ ...edit, title: e.target.value })} /></label>
              <label className="field"><span>Author</span><input className="input" value={edit.author || ''} onChange={(e) => setEdit({ ...edit, author: e.target.value })} /></label>
              <label className="field"><span>Category</span>
                <select className="input" value={edit.category || ''} onChange={(e) => setEdit({ ...edit, category: e.target.value })}>
                  {cats.map((c) => <option key={c.slug} value={c.slug}>{c.name}{c.adult ? ' (18+)' : ''}</option>)}
                </select>
              </label>
              <label className="field"><span>Language</span><input className="input" value={edit.language || ''} onChange={(e) => setEdit({ ...edit, language: e.target.value })} /></label>
              <label className="field"><span>Publication year</span><input className="input" type="number" value={edit.publication_year || ''} onChange={(e) => setEdit({ ...edit, publication_year: e.target.value })} /></label>
              <label className="field"><span>Page count</span><input className="input" type="number" min={0} value={edit.page_count || 0} onChange={(e) => setEdit({ ...edit, page_count: e.target.value })} /></label>
              <label className="field"><span>Tags</span><input className="input" value={edit.tags || ''} onChange={(e) => setEdit({ ...edit, tags: e.target.value })} /></label>
              <label className="field"><span>Content warnings</span><input className="input" value={edit.content_warnings || ''} onChange={(e) => setEdit({ ...edit, content_warnings: e.target.value })} /></label>
            </div>
            <label className="field"><span>Description</span><textarea className="input" rows={4} value={edit.description || ''} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></label>
            <div className="row" style={{ flexWrap: 'wrap', gap: '.8rem' }}>
              <label className="check"><input type="checkbox" checked={!!edit.is_adult} onChange={(e) => setEdit({ ...edit, is_adult: e.target.checked })} /> Adult (18+)</label>
              <label className="check"><input type="checkbox" checked={!!edit.is_staff_pick} onChange={(e) => setEdit({ ...edit, is_staff_pick: e.target.checked })} /> Staff pick</label>
              <label className="check"><input type="checkbox" checked={!!edit.is_bestseller} onChange={(e) => setEdit({ ...edit, is_bestseller: e.target.checked })} /> Bestseller</label>
              <label className="check"><input type="checkbox" checked={!!edit.is_hidden_gem} onChange={(e) => setEdit({ ...edit, is_hidden_gem: e.target.checked })} /> Hidden gem</label>
              <label className="check"><input type="checkbox" checked={!!edit.is_published} onChange={(e) => setEdit({ ...edit, is_published: e.target.checked })} /> Published</label>
            </div>
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button className="btn btn-ghost" onClick={() => setEditBook(null)}>Cancel</button>
              <button className="btn btn-primary" disabled={editBusy} onClick={saveEdit}>{editBusy ? 'Saving…' : <><Check size={15} /> Save changes</>}</button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
