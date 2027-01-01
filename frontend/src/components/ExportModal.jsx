import { useEffect, useState } from 'react'
import { Modal } from '../ui'

const EMPTY = {
  preparedFor: '',
  matterName: '',
  matterReference: '',
  documentName: '',
  authorName: '',
  firmName: '',
}

export default function ExportModal({
  open,
  onClose,
  onConfirm,
  defaults = {},
  title = 'Export PDF: matter details',
}) {
  const [form, setForm] = useState({ ...EMPTY, ...defaults })

  useEffect(() => {
    if (open) setForm({ ...EMPTY, ...defaults })
  }, [open, defaults])

  if (!open) return null

  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }))

  const submit = (e) => {
    e.preventDefault()
    const required = [
      ['preparedFor', 'Prepared for (client)'],
      ['matterName', 'Matter / case name'],
      ['matterReference', 'Matter reference'],
      ['documentName', 'Document reviewed'],
      ['authorName', 'Author'],
      ['firmName', 'Firm / organization'],
    ]
    for (const [key, label] of required) {
      if (!form[key]?.trim()) {
        window.alert(`${label} is required for a professional export.`)
        return
      }
    }
    onConfirm(form)
  }

  return (
    <Modal label={title} onClose={onClose} narrow>
      <form className="stack" onSubmit={submit}>
        <h2>{title}</h2>
        <p className="muted">All fields are needed. They are printed on the PDF.</p>
        <label className="field">
          Prepared for (client)
          <input value={form.preparedFor} onChange={set('preparedFor')} placeholder="e.g. Acme GmbH" required />
        </label>
        <label className="field">
          Matter / case name
          <input value={form.matterName} onChange={set('matterName')} placeholder="e.g. Acme — DPA review" required />
        </label>
        <label className="field">
          Matter reference
          <input value={form.matterReference} onChange={set('matterReference')} placeholder="e.g. MAT-2026-0142" required />
        </label>
        <label className="field">
          Document reviewed
          <input value={form.documentName} onChange={set('documentName')} placeholder="e.g. Mutual NDA v3.pdf" required />
        </label>
        <label className="field">
          Author
          <input value={form.authorName} onChange={set('authorName')} placeholder="e.g. Jane Counsel" required />
        </label>
        <label className="field">
          Firm / organization
          <input value={form.firmName} onChange={set('firmName')} placeholder="e.g. JurisGuard Legal" required />
        </label>
        <div className="row spread">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary">Generate PDF</button>
        </div>
      </form>
    </Modal>
  )
}
