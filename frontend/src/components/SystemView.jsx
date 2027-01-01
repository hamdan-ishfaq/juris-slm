import { useEffect, useState } from 'react'
import { api, isAdminRole } from '../lib/api'
import { ErrorState, PageHeader, Skeleton } from '../ui'

const yes = (ok) => (ok ? 'Reachable' : 'Not reachable')

export default function SystemView({ status, failed, onRetry, currentUser, evalStatus, onRunEval }) {
  const [evalData, setEvalData] = useState(evalStatus)
  const [evalFailed, setEvalFailed] = useState(false)

  useEffect(() => {
    if (!isAdminRole(currentUser?.role)) return
    api('/api/v1/admin/eval-status', { quiet: true }).then(setEvalData).catch(() => setEvalFailed(true))
  }, [currentUser, evalStatus])

  const header = <PageHeader title="System" lead="Which models are answering, and whether they are up." />
  if (!status) {
    return <>{header}{failed ? <ErrorState message="The server did not report its state." onRetry={onRetry} /> : <Skeleton label="Loading system status" />}</>
  }

  const tiers = status.model_tiers || {}
  const retrieval = status.retrieval || {}
  const reports = evalData?.reports || {}
  const logical = reports.logical
  const ragasNative = reports.ragas_native
  const latency = reports.latency
  const hw = status.hardware

  return (
    <>
      {header}
      <div className="card list-card">
        <h3>Models</h3>
        <dl className="defs">
          <dt>Writes answers</dt>
          <dd><span className="mono">{tiers.generation?.model || status.llm?.model || 'Unknown'}</span>, {yes(status.llm?.reachable)}</dd>
          <dt>Small helper model</dt>
          <dd><span className="mono">{tiers.aux?.model || status.aux_llm?.model || 'Unknown'}</span>, {yes(status.aux_llm?.reachable)}. Used for the wider search and for the graph.</dd>
          <dt>Search models</dt>
          <dd>Embedding: {status.models?.embedding_ready ? 'installed' : 'not installed'}. Reranker: {status.models?.reranker_ready ? 'installed' : 'not installed'}.</dd>
          <dt>Word search too</dt>
          <dd>{retrieval.hybrid_search ? 'On' : 'Off'}</dd>
          <dt>Reused answers</dt>
          <dd>{status.query_cache?.hit_rate != null ? `${(status.query_cache.hit_rate * 100).toFixed(1)}% of cached lookups` : 'No figure yet'}</dd>
          <dt>If the model declines</dt>
          <dd>The app quotes the sources instead.</dd>
        </dl>
      </div>

      {hw && (
        <div className="card list-card" data-testid="hardware-panel">
          <h3>Hardware</h3>
          <ul className="plain-list">
            {'llm_loaded' in hw && hw.llm_loaded === null && <li><strong>LLM</strong>: GPU share unknown, Ollama didn't answer</li>}
            {hw.llm_loaded && !hw.llm_loaded.length && <li><strong>LLM</strong>: not loaded right now (Ollama loads it on the next question)</li>}
            {(hw.llm_loaded || []).map((m) => <li key={m.name}><strong>LLM {m.name}</strong>: {m.gpu_percent}% on the GPU</li>)}
            <li><strong>GPU in the API container</strong>: {hw.cuda_available ? 'available' : 'not used'}</li>
            <li>
              <strong>Embedding model</strong> (turns text into numbers for search) runs on: {hw.embedding_device || 'unknown'}
              {hw.embedding_device_config && <span className="muted"> (setting: {hw.embedding_device_config})</span>}
            </li>
            <li><strong>Reranker</strong> (puts the best passages first) runs on: {hw.reranker_device || 'unknown'}</li>
            {hw.airgap_latency_profile && <li><strong>Faster local settings</strong>: on</li>}
          </ul>
          {!hw.cuda_available && <p className="muted">Search runs on the CPU so that the answering model has the whole GPU.</p>}
        </div>
      )}

      {isAdminRole(currentUser?.role) && status.environment === 'development' && (
        <div className="card list-card">
          <div className="row spread">
            <h3>Quality checks</h3>
            <button type="button" className="btn btn-secondary btn-sm" disabled={evalData?.running} onClick={onRunEval}>
              {evalData?.running ? 'Running…' : 'Run full test suite'}
            </button>
          </div>
          {evalFailed && <p className="alert alert-error">The saved quality figures could not be read.</p>}
          <dl className="defs">
            <dt>Regression questions passed</dt>
            <dd>{logical?.pass_rate != null ? `${(logical.pass_rate * 100).toFixed(1)}%` : logical?.passed != null ? `${logical.passed} of ${logical.total}` : 'Not run'}</dd>
            <dt>RAGAS faithfulness</dt>
            <dd>{ragasNative?.metrics?.faithfulness?.toFixed?.(2) ?? 'Not run'}</dd>
            <dt>Slowest 1 in 20 answers</dt>
            <dd>{latency?.p95_ms != null ? `${latency.p95_ms} ms` : 'Not run'}</dd>
          </dl>
          {evalData?.log?.length > 0 && <pre className="code-block">{evalData.log.slice(-8).join('\n')}</pre>}
        </div>
      )}

      <p className="muted">Build <span className="mono">{status.build_hash || 'unknown'}</span></p>
    </>
  )
}
