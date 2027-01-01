import { useEffect, useRef, useState } from 'react'
import { MATTER_PROMPTS, CONFIDENTIALITY_LEVELS, canUploadLevel } from '../constants/prompts'
import { formatDate } from '../lib/utils.jsx'
import { EmptyState, ErrorState, PageHeader, Skeleton } from '../ui'
import AnalysisResult from './AnalysisResult'

export const STATUS_WORDS = { pending: 'Waiting', processing: 'Reading', processed: 'Processed', ready: 'Processed', failed: 'Failed' }
const SEVERITY = { missing: ['Missing', 'failed'], aligned: ['Matches', 'processed'] }

export default function MattersView({
  matters, mattersState, onReload, matterId, setMatterId, documents, docsState, docId, setDocId,
  onCreateMatter, onDeleteMatter, onUpload, onBulkUpload, onBulkFiles, onAddSample,
  analyzeQ, setAnalyzeQ, analyzeResult, compareResult, analyzeBusy, compareBusy, onAnalyze, onCompare,
  onExportAnalyze, onExportCompare, onOpenEditor, gapBusy, gapStep, gapReport, onGapAnalysis,
  userRole, docStatuses, pollDocStatus, uploadConfidentiality, setUploadConfidentiality, bulkProgress, onOpenSource,
}) {
  const fileRef = useRef(null)
  const multiRef = useRef(null)
  const zipRef = useRef(null)
  const [dragOver, setDragOver] = useState(false)
  const [pending, setPending] = useState('')
  const docStatusesRef = useRef(docStatuses)
  docStatusesRef.current = docStatuses

  useEffect(() => {
    if (!documents.length || !pollDocStatus) return undefined

    const tick = () => {
      documents.forEach((d) => {
        const raw = docStatusesRef.current?.[d.id]
        const st = (typeof raw === 'string' ? raw : raw?.status) || d.ingest_status || d.status
        if (st !== 'processed' && st !== 'ready' && st !== 'failed') {
          pollDocStatus(d.id)
        }
      })
    }
    tick()
    const id = setInterval(tick, 2500)
    return () => clearInterval(id)
  }, [documents, pollDocStatus])

  // A change is shown as in progress and can't be started twice; errors are reported by the API layer.
  const run = async (what, action) => {
    setPending(what)
    try {
      await action()
    } catch {
      /* toast shown by the api handler */
    } finally {
      setPending('')
    }
  }

  const uploadLevels = CONFIDENTIALITY_LEVELS.filter((c) => canUploadLevel(userRole || 'member', c.value))

  // One reading of a document's state for the badge, the dropdown, the banner and the analysis panel: a final state on
  // the document wins over an older polled one.
  const docState = (doc) => {
    if (!doc) return 'pending'
    const raw = docStatuses?.[doc.id]
    const polled = typeof raw === 'string' ? raw : raw?.status
    const fromDoc = doc.ingest_status || doc.status
    return fromDoc === 'processed' || fromDoc === 'failed' || fromDoc === 'ready' ? fromDoc : polled || fromDoc || 'pending'
  }
  const selectedDoc = documents.find((d) => d.id === docId)
  const selectedProcessed = docState(selectedDoc) === 'processed'

  const statusBadge = (doc) => {
    const raw = docStatuses?.[doc.id]
    const st = docState(doc)
    const ocr = typeof raw === 'object' && raw?.ocr_used
    return (
      <span>
        <span className={`status-badge status-${st}`}>{STATUS_WORDS[st] || st}</span>
        {ocr && <span className="muted"> Read from a scan</span>}
      </span>
    )
  }

  return (
    <>
      <PageHeader title="Matter workspace" lead="One matter per case. Add its contracts, then ask about them.">
        {matterId && (
          <button type="button" className="btn btn-ghost btn-danger" disabled={Boolean(pending)} onClick={() => run('delete', () => onDeleteMatter?.(matterId))}>Delete matter</button>
        )}
        <button type="button" className="btn btn-secondary" data-tour="new-matter" disabled={Boolean(pending)} onClick={() => run('create', onCreateMatter)}>
          {pending === 'create' ? 'Creating…' : 'New matter'}
        </button>
      </PageHeader>

      {mattersState === 'loading' && <Skeleton label="Loading matters" />}
      {mattersState === 'error' && <ErrorState message="The list of matters could not be read." onRetry={onReload} />}

      <div className="matters-toolbar card">
        <label className="field">
          <span>Matter</span>
          <select data-tour="matter" value={matterId} onChange={(e) => setMatterId(e.target.value)}>
            <option value="">Select matter…</option>
            {matters.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Document</span>
          <select value={docId} onChange={(e) => setDocId(e.target.value)} disabled={!matterId}>
            <option value="">Select document…</option>
            {documents.map((d) => (
              <option key={d.id} value={d.id}>{d.filename || d.id.slice(0, 8)} ({STATUS_WORDS[docState(d)] || docState(d)})</option>
            ))}
          </select>
        </label>
        {matterId && (
          <label className="field">
            <span>Who may read new uploads</span>
            <select value={uploadConfidentiality} onChange={(e) => setUploadConfidentiality(e.target.value)}>
              {uploadLevels.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
            </select>
          </label>
        )}
      </div>

      {!matterId && mattersState === 'ready' && (
        <EmptyState title={matters.length ? 'Choose a matter' : 'No matters yet'}>
          <p className="muted">{matters.length ? 'Pick one in the list above, or start a new one.' : 'Start one with “New matter” above. Then add a contract to it.'}</p>
        </EmptyState>
      )}

      {matterId && (
        <div
          className={`dropzone card ${dragOver ? 'drag-over' : ''}`}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            const f = e.dataTransfer.files[0]
            if (f) run('upload', () => onUpload(f))
          }}
        >
          <p><strong>Drop files here</strong>, or choose one file, several files or a zip.</p>
          {bulkProgress && <p className="muted" role="status">{bulkProgress}</p>}
          <div className="row">
            <button type="button" className="btn btn-secondary" disabled={Boolean(pending)} onClick={() => fileRef.current?.click()}>
              {pending === 'upload' ? 'Uploading…' : 'Upload document'}
            </button>
            <button type="button" className="btn btn-secondary" disabled={Boolean(pending)} onClick={() => multiRef.current?.click()}>Upload several</button>
            <button type="button" className="btn btn-secondary" disabled={Boolean(pending)} onClick={() => zipRef.current?.click()}>Upload zip</button>
            <button type="button" className="btn btn-ghost" data-tour="sample" data-testid="sample-contract" disabled={Boolean(pending)} onClick={() => run('sample', onAddSample)}>
              {pending === 'sample' ? 'Adding…' : 'Add the sample contract'}
            </button>
          </div>
          <input ref={fileRef} type="file" hidden onChange={(e) => { const f = e.target.files[0]; if (f) run('upload', () => onUpload(f)) }} />
          <input ref={multiRef} type="file" multiple hidden onChange={(e) => { const f = e.target.files; if (f?.length) run('upload', () => onBulkFiles(f)) }} />
          <input ref={zipRef} type="file" accept=".zip" hidden onChange={(e) => { const f = e.target.files[0]; if (f) run('upload', () => onBulkUpload(f)) }} />
        </div>
      )}

      {matterId && docsState === 'loading' && <Skeleton label="Loading documents" />}
      {matterId && docsState === 'error' && <ErrorState message="The documents of this matter could not be read." onRetry={onReload} />}
      {matterId && docsState === 'ready' && !documents.length && (
        <EmptyState title="No documents in this matter">
          <p className="muted">Add a contract above, or try the invented sample contract.</p>
        </EmptyState>
      )}

      {documents.length > 0 && (
        <div className="doc-table card list-card">
          <table className="table">
            <thead>
              <tr><th>File</th><th>Status</th><th>Who may read it</th><th>Uploaded</th></tr>
            </thead>
            <tbody>
              {documents.map((d) => (
                <tr key={d.id} className={`clickable ${d.id === docId ? 'selected' : ''}`} onClick={() => setDocId(d.id)}>
                  <td><button type="button" className="link-cell" aria-pressed={d.id === docId}>{d.filename}</button></td>
                  <td data-label="Status">{statusBadge(d)}</td>
                  <td data-label="Who may read it">{CONFIDENTIALITY_LEVELS.find((c) => c.value === (d.confidentiality || 'internal'))?.label || d.confidentiality}</td>
                  <td data-label="Uploaded">{formatDate(d.uploaded_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {docId && selectedDoc && !selectedProcessed && (
        <p className="alert alert-warn" role="status">
          {docState(selectedDoc) === 'failed'
            ? 'This document could not be read. Upload it again, or try a text or DOCX copy.'
            : <>The app is still reading this document. Questions open when its status is <strong>Processed</strong>.</>}
        </p>
      )}

      {docId && selectedProcessed && (
        <div className="analyze-section card reading">
          <h3>Ask about this document</h3>
          <div className="choices" style={{ marginBottom: '0.75rem' }}>
            {MATTER_PROMPTS.map((p) => (
              <button key={p.label} type="button" className="choice" aria-pressed={analyzeQ === p.text} onClick={() => setAnalyzeQ(p.text)}>{p.label}</button>
            ))}
          </div>
          <textarea aria-label="Your question about this document" value={analyzeQ} onChange={(e) => setAnalyzeQ(e.target.value)} rows={2} />
          <div className="row">
            <button type="button" className="btn btn-primary" data-tour="analyze" disabled={analyzeBusy || !analyzeQ.trim()} onClick={() => run('analyze', onAnalyze)}>
              {analyzeBusy ? 'Reading the clauses…' : 'Analyze clauses'}
            </button>
            <button type="button" className="btn btn-secondary" disabled={compareBusy} onClick={() => run('compare', onCompare)}>{compareBusy ? 'Comparing…' : 'Compare with the law'}</button>
            <button type="button" className="btn btn-secondary" disabled={gapBusy} onClick={onGapAnalysis}>{gapBusy ? 'Looking for gaps…' : 'Run gap analysis'}</button>
            <button type="button" className="btn btn-ghost" onClick={() => run('editor', onOpenEditor)}>Open contract editor</button>
          </div>
          {gapBusy && gapStep && <p className="muted" role="status">Gap analysis step: {String(gapStep).replace(/[_:]/g, ' ')}</p>}
        </div>
      )}

      {analyzeResult && analyzeResult.document_id === docId && (
        <AnalysisResult result={analyzeResult} onExport={() => run('export', onExportAnalyze)} onOpenSource={onOpenSource} />
      )}

      {gapReport && (
        <div className="card list-card">
          <h3>Gap report</h3>
          <p className="muted">{gapReport.summary}</p>
          <p className="muted">A clause reported missing may still be there. Check the contract before relying on it.</p>
          <table className="table">
            <thead><tr><th>Finding</th><th>Law</th><th>Gap</th><th>Suggestion</th></tr></thead>
            <tbody>
              {(gapReport.gaps || []).map((g, i) => {
                const [word, cls] = SEVERITY[g.severity] || [g.severity, 'processing']
                return (
                  <tr key={i}>
                    <td data-label="Finding"><span className={`status-badge status-${cls}`}>{word}</span></td>
                    <td data-label="Law">{g.law_reference}</td>
                    <td data-label="Gap">{g.gap_description}</td>
                    <td data-label="Suggestion">{g.recommendation}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {compareResult && compareResult.document_id === docId && (
        <div className="card reading compare-result">
          <div className="row spread">
            <h3>Compared with the law</h3>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => run('export', onExportCompare)}>Export report</button>
          </div>
          <div className="prose">{renderCompare(compareResult)}</div>
        </div>
      )}
    </>
  )
}

function renderCompare(result) {
  return result.comparison_result || result.answer || 'The comparison came back empty.'
}
