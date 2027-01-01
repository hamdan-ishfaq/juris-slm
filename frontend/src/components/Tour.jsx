import { useEffect } from 'react'

// The guided path through the real screens. A step is finished by doing it, not by pressing "next".
const STEPS = [
  { title: 'Open a matter', view: 'matters', targets: ['new-matter', 'matter'], text: 'A matter holds the files of one case. Create a new one, or pick one you have.' },
  { title: 'Add the sample contract', view: 'matters', targets: ['sample', 'matter', 'new-matter'], text: 'It is an invented non-disclosure agreement. The app then reads it, which takes a moment.' },
  { title: 'Ask about it', view: 'matters', targets: ['analyze', 'matter'], text: 'A question is already filled in. Change it if you like, then start it with the highlighted button.' },
  { title: 'Open a source', view: 'matters', targets: ['source', 'analyze'], text: 'Open the first passage under Sources and compare it with the answer.' },
  { title: 'See it in the audit trail', view: 'audit', targets: ['audit-entry', 'nav-audit', 'menu'], text: 'Everything you just did was recorded. Open the audit trail.' },
]
export const LAST_STEP = STEPS.length

// The last one on screen: on a phone an opened source sheet comes after the button that opened it.
const visible = (id) => [...document.querySelectorAll(`[data-tour="${id}"]`)].reverse().find((el) => el.offsetParent && !el.disabled)

export default function Tour({ step, view, isAdmin, reading, onNavigate, onSkip }) {
  const current = STEPS[step]
  // Once finished, the new audit entry stays marked.
  const targets = current ? current.targets : ['audit-entry']
  const key = targets.join()

  // Marks the real control for this step, wherever it is on screen now.
  useEffect(() => {
    let marked
    const mark = () => {
      const next = targets.map(visible).find(Boolean)
      if (next === marked) return
      marked?.removeAttribute('data-tour-active')
      next?.setAttribute('data-tour-active', 'true')
      marked = next
    }
    mark()
    const id = setInterval(mark, 300)
    return () => {
      clearInterval(id)
      marked?.removeAttribute('data-tour-active')
    }
  }, [key])

  const go = () => {
    if (current.view === 'matters') onNavigate('matters')
    setTimeout(() => {
      const el = current.targets.map(visible).find(Boolean)
      el?.scrollIntoView({ block: 'center' })
      ;(el?.matches('button, select, a') ? el : el?.querySelector('button'))?.focus()
    }, 100)
  }

  if (step >= LAST_STEP) {
    return (
      <section className="tour card" aria-label="Guided path" data-testid="tour">
        <div>
          <h2>That is the whole path</h2>
          <p>
            You added a contract, asked about it, read the source{isAdmin ? ' and found the entry in the audit trail' : ''}.
            {!isAdmin && ' The app recorded it too; only administrators can read the audit trail.'}
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={onSkip}>Close</button>
      </section>
    )
  }

  return (
    <section className="tour card" aria-label="Guided path" data-testid="tour">
      <div aria-live="polite">
        <span className="tour-count">Step {step + 1} of {LAST_STEP}</span>
        <h2>{current.title}</h2>
        <p>{reading && step === 1 ? 'The app is reading the contract. The next step opens when it is done.' : current.text}</p>
      </div>
      <div className="row">
        {(step < 4 || view !== 'audit') && (
          <button type="button" className="btn btn-secondary btn-sm" onClick={go}>Show me where</button>
        )}
        <button type="button" className="btn btn-ghost btn-sm" onClick={onSkip}>Skip the guided path</button>
      </div>
    </section>
  )
}
