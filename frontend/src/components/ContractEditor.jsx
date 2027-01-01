import { useEffect, useState } from 'react'
import { Modal } from '../ui'

export default function ContractEditor({ open, onClose, filename, workspace, onSave, onExportDocx, onAddAnnotation, saving }) {
  const [text, setText] = useState('')
  const [versionNumber, setVersionNumber] = useState(null)
  const [comment, setComment] = useState('')
  const [selectedClause, setSelectedClause] = useState('')

  useEffect(() => {
    if (workspace) {
      setText(workspace.content_text || '')
      setVersionNumber(workspace.version_number)
    }
  }, [workspace])

  if (!open) return null

  const clauses = workspace?.clauses || []

  return (
    <Modal label="Contract editor" onClose={onClose}>
      <header className="row spread">
        <div>
          <h2>Contract editor</h2>
          <p className="muted">{filename}, version {versionNumber || 1}</p>
        </div>
        <button type="button" className="btn btn-ghost" onClick={onClose}>Close</button>
      </header>
      <div className="editor-body">
        <aside>
          <h3>Clauses</h3>
          <ul className="plain-list">
            {clauses.map((c) => (
              <li key={c.id}>
                <button type="button" className={`clause-link ${selectedClause === c.id ? 'active' : ''}`} aria-pressed={selectedClause === c.id} onClick={() => setSelectedClause(c.id)}>
                  {c.title || c.id}
                </button>
              </li>
            ))}
            {!clauses.length && <li className="muted">No separate clauses were found in this file.</li>}
          </ul>
        </aside>
        <div className="stack">
          <textarea className="contract-textarea" aria-label="Contract text" value={text} onChange={(e) => setText(e.target.value)} rows={18} />
          <div className="row">
            <input type="text" aria-label="Note on the selected clause" placeholder="Note on the selected clause" value={comment} onChange={(e) => setComment(e.target.value)} style={{ flex: 1 }} />
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={!comment.trim() || !selectedClause}
              onClick={async () => {
                try {
                  await onAddAnnotation?.(selectedClause, comment.trim())
                  setComment('')
                } catch {
                  /* toast shown by the api handler; the note stays */
                }
              }}
            >
              Add note
            </button>
          </div>
        </div>
      </div>
      <footer className="row">
        <button type="button" className="btn btn-primary" disabled={saving || !text.trim()} onClick={() => onSave?.(text, versionNumber)}>
          {saving ? 'Saving…' : 'Save version'}
        </button>
        <button type="button" className="btn btn-secondary" onClick={onExportDocx}>Export DOCX</button>
      </footer>
    </Modal>
  )
}
