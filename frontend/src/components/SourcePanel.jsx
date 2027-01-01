import { useEffect, useRef } from 'react'
import { highlightSnippet, matchLevel } from '../lib/utils.jsx'

/* Beside the answer on desktop. On a phone it is a sheet that one tap opens. */
export default function SourcePanel({ sources, query, activeIdx, onSelect, open, onClose }) {
  const active = useRef(null)
  useEffect(() => {
    if (activeIdx != null) active.current?.scrollIntoView({ block: 'nearest' })
  }, [activeIdx, open])

  if (!sources?.length) {
    return (
      <aside className="source-panel card reading none" aria-label="Sources">
        <h3>Sources</h3>
        <p className="muted">After an answer, the passages it was written from are listed here. Open one to read it in full.</p>
      </aside>
    )
  }

  return (
    <aside className={`source-panel card reading ${open ? 'open' : ''}`} aria-label="Sources">
      <header>
        <h3>Sources ({sources.length})</h3>
        <button type="button" className="btn btn-ghost btn-sm sources-close" onClick={onClose}>Close</button>
      </header>
      <div className="source-list">
        {sources.map((s, i) => {
          const isActive = activeIdx === i
          const match = matchLevel(s.rerank_score)
          return (
            <button
              type="button"
              key={i}
              ref={isActive ? active : null}
              className={`source-card ${isActive ? 'active' : ''}`}
              aria-expanded={isActive}
              data-tour={i === 0 ? 'source' : undefined}
              onClick={() => onSelect(isActive ? null : i)}
            >
              <strong>[{i + 1}] {s.label || s.source || 'Source'}</strong>
              {match && <span className="source-note">{match} to your question</span>}
              {s.graph_path && <span className="source-note">Added because the cited provision links to it: {s.graph_path}</span>}
              <span className="source-snippet">{highlightSnippet(s.content || '', query)}</span>
            </button>
          )
        })}
      </div>
    </aside>
  )
}
