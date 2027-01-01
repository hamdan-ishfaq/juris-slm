import { EmptyState, PageHeader } from '../ui'

export default function GraphView({
  matters, matterId, setMatterId, documents, docId, setDocId, graph, onLoad, onExtract, loading, extractLoading, loadError,
}) {
  const nodes = graph.nodes || []
  const byId = new Map(nodes.map((n) => [String(n.id), n.name]))
  const nodeName = (id) => byId.get(String(id)) || String(id).slice(0, 8)
  const edges = graph.edges || []
  const processedDocs = documents.filter(
    (d) => (d.ingest_status || d.status) === 'processed' || (d.ingest_status || d.status) === 'ready',
  )
  const hasGraph = nodes.length > 0 || edges.length > 0
  const selectedMatter = matters.find((m) => m.id === matterId)

  return (
    <>
      <PageHeader title="Graph" lead="The parties, terms and links the app found in one contract.">
        <button type="button" className="btn btn-secondary" disabled={!docId || loading} onClick={onLoad}>
          {loading ? 'Loading…' : 'Show saved graph'}
        </button>
        <button type="button" className="btn btn-primary" disabled={!docId || extractLoading} onClick={onExtract}>
          {extractLoading ? 'Extracting…' : 'Extract graph'}
        </button>
      </PageHeader>

      <div className="matters-toolbar card">
        <label className="field">
          <span>Matter</span>
          <select value={matterId} onChange={(e) => { setMatterId(e.target.value); setDocId('') }}>
            <option value="">Select…</option>
            {matters.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Document</span>
          <select value={docId} onChange={(e) => setDocId(e.target.value)} disabled={!matterId}>
            <option value="">{processedDocs.length ? 'Select…' : 'No processed documents'}</option>
            {processedDocs.map((d) => <option key={d.id} value={d.id}>{d.filename}</option>)}
          </select>
        </label>
        {selectedMatter && <p className="muted">{processedDocs.length} processed document{processedDocs.length === 1 ? '' : 's'}</p>}
      </div>

      {loadError && <p className="alert alert-warn" role="alert">{loadError}</p>}
      {extractLoading && <p className="muted" role="status"><span className="spinner" aria-hidden="true" /> Reading the contract. This can take a while.</p>}

      {!hasGraph ? (
        <EmptyState title="Nothing to show yet" data-testid="graph-empty">
          <p className="muted">
            {!matters.length
              ? 'Create a matter under Matters and add a contract to it first.'
              : matterId && !processedDocs.length
                ? 'This matter has no processed document. Add one under Matters and wait until it is processed.'
                : docId
                  ? 'Choose “Extract graph” to have the app read this document, or “Show saved graph” if it was done before.'
                  : 'Choose a matter and one of its documents above.'}
          </p>
        </EmptyState>
      ) : (
        <>
          <p className="muted">{nodes.length} names and terms, {edges.length} links between them. A model found these, so check them against the contract.</p>
          <div className="two">
            <div className="card list-card">
              <h3>Names and terms</h3>
              <ul className="entity-list plain-list">
                {nodes.map((n, i) => (
                  <li key={n.id || i}>
                    <strong>{n.name}</strong> <span className="muted">({n.type || 'term'})</span>
                    {n.description && <p className="muted">{n.description}</p>}
                  </li>
                ))}
              </ul>
            </div>
            <div className="card list-card">
              <h3>Links</h3>
              <ul className="plain-list">
                {edges.map((e, i) => (
                  <li key={e.id || i}>
                    {nodeName(e.source)} <strong>{String(e.type || e.relation || 'relates to').replace(/_/g, ' ').toLowerCase()}</strong> {nodeName(e.target)}
                  </li>
                ))}
                {!edges.length && <li className="muted">No links were found.</li>}
              </ul>
            </div>
          </div>
        </>
      )}
    </>
  )
}
