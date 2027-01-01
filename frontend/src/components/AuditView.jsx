import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import { formatDate } from '../lib/utils.jsx'
import { EmptyState, ErrorState, PageHeader, Skeleton } from '../ui'

const ACTIONS = {
  chat: 'Asked a question',
  upload: 'Uploaded a file',
  analyze: 'Asked about a document',
  compare: 'Compared with the law',
  create: 'Created',
  delete: 'Deleted',
  export: 'Exported',
  invite_member: 'Invited a member',
  remove_member: 'Removed a member',
  graph_extract: 'Extracted names and links',
  agent_step: 'Gap analysis step',
  gap_analysis_complete: 'Finished a gap analysis',
  mcp_tool: 'Law lookup by a connected assistant',
}
const THINGS = { matter: 'Matter', document: 'Document', query: 'Question', thread: 'Conversation', gap_analysis: 'Document', law_corpus: 'Law texts', user: 'User' }
const DETAIL_NAMES = {
  name: 'Name', filename: 'File', question: 'Question', model: 'Model', source_count: 'Sources used', risk_level: 'Word-check risk',
  confidentiality: 'Who may read it', cached: 'Reused an earlier answer', use_law_corpus: 'Searched the laws', role: 'Role',
  nodes: 'Names found', edges: 'Links found',
}
const word = (action) => ACTIONS[action] || action.replace(/_/g, ' ')
const value = (v) => (v === true ? 'Yes' : v === false ? 'No' : typeof v === 'object' ? JSON.stringify(v) : String(v))
const summary = (e) => {
  const d = e.details || {}
  return d.question || d.filename || d.name || (d.source_count != null ? `${d.source_count} sources used` : '')
}

export default function AuditView({ isAdmin }) {
  const [events, setEvents] = useState([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState('')
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [action, setAction] = useState('')
  const [live, setLive] = useState(false)
  const [selected, setSelected] = useState(null)
  const [since, setSince] = useState('')
  const [exporting, setExporting] = useState(false)

  const load = async (quiet) => {
    if (!isAdmin) {
      setLoading(false)
      return
    }
    if (!quiet) setLoading(true)
    try {
      const params = new URLSearchParams({ page: String(page), page_size: '50' })
      if (action) params.set('action', action)
      if (since) params.set('since', since)
      const data = await api(`/api/v1/audit?${params}`)
      setEvents(data.items || [])
      setTotal(data.total || 0)
      setFailed('')
    } catch (e) {
      setFailed(e.message || 'The audit trail could not be read.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [page, action, since, isAdmin])

  useEffect(() => {
    if (!live || !isAdmin) return undefined
    const id = setInterval(() => load(true), 5000)
    return () => clearInterval(id)
  }, [live, isAdmin, page, action, since])

  const exportCsv = async () => {
    setExporting(true)
    try {
      const blob = await api('/api/v1/audit/export')
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'audit_export.csv'
      a.click()
      URL.revokeObjectURL(url)
    } catch {
      /* toast shown by the api handler */
    } finally {
      setExporting(false)
    }
  }

  if (!isAdmin) {
    return (
      <>
        <PageHeader title="Audit trail" />
        <EmptyState title="Only administrators can read this">
          <p className="muted">What you do is recorded. Ask an administrator of your organisation if you need an entry.</p>
        </EmptyState>
      </>
    )
  }

  return (
    <>
      <PageHeader title="Audit trail" lead="Who did what, and when. Each entry is chained to the one before it, so a later change can be detected.">
        <button type="button" className="btn btn-ghost" aria-pressed={live} onClick={() => setLive(!live)}>{live ? 'Stop refreshing' : 'Refresh every 5 s'}</button>
        <button type="button" className="btn btn-secondary" disabled={exporting} onClick={exportCsv}>Export CSV</button>
      </PageHeader>

      <div className="card matters-toolbar">
        <label className="field">
          <span>Kind</span>
          <select value={action} onChange={(e) => { setAction(e.target.value); setPage(1) }}>
            <option value="">All actions</option>
            {['chat', 'upload', 'analyze', 'compare'].map((a) => <option key={a} value={a}>{ACTIONS[a]}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Since</span>
          <input type="datetime-local" onChange={(e) => setSince(e.target.value ? new Date(e.target.value).toISOString() : '')} />
        </label>
        <p className="muted">{total} entries</p>
      </div>

      {loading && <Skeleton label="Loading the audit trail" />}
      {!loading && failed && <ErrorState message={failed} onRetry={() => load()} />}
      {!loading && !failed && !events.length && (
        <EmptyState title="No entries here">
          <p className="muted">{action || since ? 'Nothing matches these filters. Clear them to see everything.' : 'Ask a question or upload a file and it shows up here.'}</p>
        </EmptyState>
      )}

      {!loading && !failed && events.length > 0 && (
        <div className="card list-card">
          <table className="table audit-table">
            <thead><tr><th>Time</th><th>What happened</th><th>On</th><th>Detail</th></tr></thead>
            <tbody>
              {events.map((e, i) => (
                <tr key={e.id} className="clickable" data-tour={i === 0 ? 'audit-entry' : undefined} onClick={() => setSelected(e)}>
                  <td data-label="Time">{formatDate(e.timestamp)}</td>
                  <td><button type="button" className="link-cell">{word(e.action)}</button></td>
                  <td data-label="On">{THINGS[e.resource_type] || e.resource_type}</td>
                  <td data-label="Detail">{summary(e).slice(0, 90) || <span className="muted">Open the entry</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="row">
            <button type="button" className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</button>
            <span>Page {page}</span>
            <button type="button" className="btn btn-ghost btn-sm" disabled={events.length < 50} onClick={() => setPage((p) => p + 1)}>Next</button>
          </div>
        </div>
      )}

      {selected && (
        <aside className="drawer card" aria-label="Entry">
          <div className="row spread">
            <h3>{word(selected.action)}</h3>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSelected(null)}>Close</button>
          </div>
          <dl className="defs">
            <dt>Time</dt><dd>{formatDate(selected.timestamp)}</dd>
            <dt>On</dt><dd>{THINGS[selected.resource_type] || selected.resource_type}</dd>
            {selected.resource_id && <><dt>ID</dt><dd className="mono">{selected.resource_id}</dd></>}
            <dt>Person ID</dt><dd className="mono">{selected.user_id}</dd>
            {Object.entries(selected.details || {}).filter(([k, v]) => v != null && !k.endsWith('_id') && k !== 'question_hash').map(([k, v]) => (
              <div key={k} style={{ display: 'contents' }}><dt>{DETAIL_NAMES[k] || k.replace(/_/g, ' ')}</dt><dd>{value(v)}</dd></div>
            ))}
          </dl>
        </aside>
      )}
    </>
  )
}
