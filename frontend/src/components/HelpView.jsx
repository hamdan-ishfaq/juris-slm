import { PageHeader } from '../ui'

const MODES = [
  ['Ask about the law', 'Research', 'No', 'GDPR, BGB, BDSG, EU AI Act'],
  ['Ask about one contract', 'Matters, then Analyze clauses', 'Yes, and wait until it is processed', 'That document only'],
  ['Compare with the law', 'Matters, then Compare with the law', 'Same', 'The document and the law texts'],
]
const ROLES = [
  ['Member', 'Internal', 'Internal', 'No'],
  ['Matter lead', 'Also restricted', 'Also restricted', 'No'],
  ['Administrator', 'Also privileged', 'Also privileged', 'Yes'],
  ['Owner', 'All', 'All', 'Yes, and manages users'],
]

function Table({ head, rows }) {
  return (
    <table className="table">
      <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>
        {rows.map((r) => <tr key={r[0]}>{r.map((c, i) => <td key={i} data-label={i ? head[i] : undefined}>{i ? c : <strong>{c}</strong>}</td>)}</tr>)}
      </tbody>
    </table>
  )
}

export default function HelpView({ onRestartTour }) {
  return (
    <>
      <PageHeader title="User guide" lead="Where to ask what, who can see what, and questions to try.">
        <button type="button" className="btn btn-primary" onClick={onRestartTour}>Restart the guided path</button>
      </PageHeader>
      <div className="card list-card">
        <h2>Two modes</h2>
        <p className="muted">Research answers from the law. Matters answers from your contracts.</p>
        <Table head={['What you want', 'Where', 'Upload needed', 'What is searched']} rows={MODES} />
      </div>
      <div className="card list-card">
        <h2>Questions to try</h2>
        <ul>
          <li>What is lawful processing under GDPR Article 6?</li>
          <li>What are processor obligations under Article 28?</li>
          <li>What is the right to erasure under Article 17?</li>
          <li>What is a purchase contract under BGB Section 433?</li>
          <li>When is consent valid under Article 7?</li>
        </ul>
        <p className="muted">The app declines questions that are too short (“law”), name an article that does not exist, or try to change its instructions. It catches only plain attempts.</p>
      </div>
      <div className="card list-card">
        <h2>Who can see what</h2>
        <Table head={['Role', 'Can read', 'Can upload', 'Audit and admin']} rows={ROLES} />
        <p className="muted">You belong to one organisation. Its matters, documents, conversations and audit trail are not visible to another.</p>
      </div>
      <div className="card list-card">
        <h2>Working on a matter</h2>
        <ol>
          <li>Create or choose a matter.</li>
          <li>Upload PDF, DOCX, TXT or a zip, and choose who may read it.</li>
          <li>Wait until the status is Processed.</li>
          <li>Analyze clauses, or compare with the law.</li>
          <li>Export the report.</li>
        </ol>
      </div>
    </>
  )
}
