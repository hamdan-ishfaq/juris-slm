import { useEffect, useState } from 'react'
import SourcePanel from './SourcePanel'
import { renderAnswer } from '../lib/utils.jsx'
import { verificationText } from '../lib/verification'

const TOPICS = {
  confidentiality: 'Confidentiality',
  disclosure: 'Disclosure',
  termination: 'Ending the contract',
  data_processing: 'Data processing',
  transfer: 'Transfers',
  liability: 'Liability',
}
const LEVELS = { high: 'High', medium: 'Medium', low: 'Low' }

// The answer beside its sources, then what the fixed word checks found.
export default function AnalysisResult({ result, onExport, onOpenSource }) {
  const [active, setActive] = useState(null)
  const [sheet, setSheet] = useState(false)
  useEffect(() => { setActive(null); setSheet(false) }, [result])

  const sources = result.sources || []
  const { risk, playbook, structured } = result
  const open = (i) => {
    setActive(i)
    setSheet(true)
    if (i != null) onOpenSource?.()
  }
  const signals = [...(risk?.high_signals || []), ...(risk?.medium_signals || [])]

  return (
    <div className="stack">
      <div className="split">
        <section className="card reading" aria-label="Answer about this document">
          <span className="bubble-label">{result.answer_mode === 'refused' ? 'No answer given' : result.answer_mode === 'extractive' ? 'Quoted from the sources' : 'Answer'}</span>
          <p className="muted">You asked: {result.question}</p>
          <div className="answer-body">{renderAnswer(result.answer, open, sources.length)}</div>
          {sources.length > 0 && (
            <button type="button" className="btn btn-secondary btn-sm sources-open" data-tour="source" onClick={() => setSheet(true)}>
              See sources ({sources.length})
            </button>
          )}
          <p className="answer-note muted">
            {result.answer_mode === 'refused' ? 'No answer was written, so there was nothing to check.' : verificationText(null)}
          </p>
          <div className="answer-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={onExport}>Export report</button>
          </div>
        </section>
        <SourcePanel sources={sources} query={result.question} activeIdx={active} onSelect={open} open={sheet} onClose={() => setSheet(false)} />
      </div>

      <div className="two">
        {risk && (
          <section className="card reading">
            <h3>Word check: {LEVELS[risk.risk_level] || 'Unknown'} risk</h3>
            <p className="muted">From fixed word lists run over the file, not from reading the contract. Treat it as a reminder of where to look.</p>
            {signals.length > 0 && <p>Terms found: {signals.join(', ')}</p>}
          </section>
        )}
        {playbook?.length > 0 && (
          <section className="card reading">
            <h3>Checklist phrases</h3>
            <p className="muted">Whether each expected phrase appears in the file.</p>
            <ul className="plain-list">
              {playbook.map((item) => (
                <li key={item.id || item.label} className={item.passed ? '' : 'fail'}>
                  <strong>{item.passed ? 'Found' : 'Not found'}:</strong> {item.label}
                </li>
              ))}
            </ul>
          </section>
        )}
        {structured?.clauses?.length > 0 && (
          <section className="card reading">
            <h3>Topics the file mentions</h3>
            <ul className="plain-list">
              {structured.clauses.map((c) => <li key={c.clause_type}>{TOPICS[c.clause_type] || c.clause_type}</li>)}
            </ul>
          </section>
        )}
      </div>
    </div>
  )
}
