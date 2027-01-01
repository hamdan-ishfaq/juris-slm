import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { EmptyState, ErrorState, PageHeader, Skeleton } from '../ui'
import { STATUS_WORDS } from './MattersView'

export default function CorpusView({ stats, loading, isAdmin, onRetry }) {
  const [sources, setSources] = useState([])
  const [uploading, setUploading] = useState(false)
  const [done, setDone] = useState('')
  const [title, setTitle] = useState('')
  const [jurisdiction, setJurisdiction] = useState('eu')
  const fileRef = useRef(null)

  const loadSources = () => {
    if (!isAdmin) return
    api('/api/v1/admin/corpus/sources').then(setSources).catch(() => setSources([]))
  }

  useEffect(() => {
    loadSources()
    const t = setInterval(loadSources, 5000)
    return () => clearInterval(t)
  }, [isAdmin])

  const onUpload = async (file) => {
    if (!file || !title.trim()) return
    setUploading(true)
    setDone('')
    try {
      const fd = new FormData()
      fd.append('file', file)
      fd.append('title', title.trim())
      fd.append('jurisdiction', jurisdiction)
      await api('/api/v1/admin/corpus/upload', { method: 'POST', body: fd })
      setDone(`“${title.trim()}” uploaded. It is read in the background.`)
      setTitle('')
      loadSources()
    } catch {
      /* toast shown by the api handler */
    } finally {
      setUploading(false)
    }
  }

  const reingest = async (id) => {
    setDone('')
    try {
      await api(`/api/v1/admin/corpus/sources/${id}/ingest`, { method: 'POST' })
      setDone('Reading it again.')
      loadSources()
    } catch {
      /* toast shown by the api handler */
    }
  }

  const header = <PageHeader title="Corpus" lead="The texts the app can search, counted in passages." />
  if (loading) return <>{header}<Skeleton label="Loading the law texts" /></>
  if (!stats || (!('total_chunks' in stats) && !stats.by_source)) {
    return <>{header}<ErrorState message="The figures for the law texts are not available." onRetry={onRetry} /></>
  }

  const bySource = stats.by_source || stats.sources || {}

  return (
    <>
      {header}
      <dl className="facts">
        <div><dt>Searchable passages</dt><dd>{stats.total_chunks ?? 'Unknown'}</dd></div>
        {Object.entries(bySource).map(([name, count]) => <div key={name}><dt>{name === 'contract' ? 'From uploaded contracts' : name}</dt><dd>{count} passages</dd></div>)}
      </dl>

      {!Object.keys(bySource).length && (
        <EmptyState title="No law texts are loaded">
          <p className="muted">Research has no law to search yet. Upload a text below, or ask whoever installed the app to load the standard laws.</p>
        </EmptyState>
      )}

      {isAdmin && (
        <div className="card">
          <h3>Upload law corpus</h3>
          <p className="muted">Add a regulation as TXT, PDF or Markdown. Give it a title first.</p>
          <div className="row">
            <input type="text" aria-label="Title" placeholder="Title, for example UK GDPR excerpt" value={title} onChange={(e) => setTitle(e.target.value)} style={{ flex: '2 1 14rem' }} />
            <select aria-label="Jurisdiction" value={jurisdiction} onChange={(e) => setJurisdiction(e.target.value)}>
              <option value="eu">EU</option>
              <option value="de">Germany</option>
              <option value="uk">UK</option>
              <option value="general">General</option>
            </select>
            <button type="button" className="btn btn-primary" onClick={() => fileRef.current?.click()} disabled={uploading || !title.trim()}>
              {uploading ? 'Uploading…' : 'Choose file'}
            </button>
          </div>
          {done && <p className="alert" role="status">{done}</p>}
          <input ref={fileRef} type="file" accept=".txt,.pdf,.md" hidden onChange={(e) => e.target.files[0] && onUpload(e.target.files[0])} />
        </div>
      )}

      {isAdmin && sources.length > 0 && (
        <div className="card list-card">
          <h3>Uploaded texts</h3>
          <table className="table">
            <thead><tr><th>Title</th><th>Short name</th><th>Jurisdiction</th><th>Status</th><th className="num">Passages</th><th>Action</th></tr></thead>
            <tbody>
              {sources.map((s) => (
                <tr key={s.id}>
                  <td>{s.title}</td>
                  <td data-label="Short name"><code>{s.slug}</code></td>
                  <td data-label="Jurisdiction">{s.jurisdiction}</td>
                  <td data-label="Status"><span className={`status-badge status-${s.status}`}>{STATUS_WORDS[s.status] || s.status}</span></td>
                  <td className="num" data-label="Passages">{s.chunk_count}</td>
                  <td><button type="button" className="btn btn-ghost btn-sm" onClick={() => reingest(s.id)}>Read again</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
