import { useEffect, useRef, useState } from 'react'

/* Theme: light unless the system or the reader's last choice says dark. */
const THEME_KEY = 'jg-theme'
export function applyStoredTheme() {
  const saved = localStorage.getItem(THEME_KEY)
  const dark = saved ? saved === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches
  document.documentElement.classList.toggle('dark', dark)
}

export function ThemeToggle() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const toggle = () => {
    document.documentElement.classList.toggle('dark', !dark)
    localStorage.setItem(THEME_KEY, dark ? 'light' : 'dark')
    setDark(!dark)
  }
  return (
    <button type="button" className="icon-btn" onClick={toggle} aria-label={dark ? 'Use light theme' : 'Use dark theme'}>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        {dark ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2" />
          </>
        ) : (
          <path d="M21 13A9 9 0 1111 3a7 7 0 0010 10z" />
        )}
      </svg>
    </button>
  )
}

export function Wallpaper() {
  return (
    <svg className="wallpaper" viewBox="0 0 1600 1000" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <rect className="wall-1" x="-160" y="250" width="620" height="620" rx="120" />
      <rect className="wall-2" x="930" y="-250" width="760" height="760" rx="148" />
      <rect className="wall-3" x="560" y="560" width="560" height="560" rx="108" />
      <rect className="wall-4" x="1230" y="610" width="300" height="300" rx="58" />
    </svg>
  )
}

/* Where the model runs, from the server's settings (/api/v1/config/branding). Nothing is shown if it can't be read. */
const PLACES = {
  this_machine: 'Runs on this machine',
  own_network: 'Model runs on your own network',
  cloud: 'Cloud model is on',
}
export function DataLocation({ location }) {
  if (!PLACES[location]) return null
  return (
    <span className={`where ${location === 'cloud' ? 'cloud' : ''}`} data-testid="data-location">
      {PLACES[location]}
    </span>
  )
}

export function CloudWarning({ location }) {
  if (location !== 'cloud') return null
  return (
    <p className="alert alert-error" role="note" data-testid="cloud-warning">
      Cloud model is on: your questions and the passages used to answer them are sent to a service outside your network.
    </p>
  )
}

export function PageHeader({ title, lead, children }) {
  return (
    <header className="page-head">
      <div>
        <h1>{title}</h1>
        {lead && <p>{lead}</p>}
      </div>
      {children && <div className="row">{children}</div>}
    </header>
  )
}

export function EmptyState({ title, children, ...props }) {
  return (
    <div className="card list-card empty" {...props}>
      <h3>{title}</h3>
      {children}
    </div>
  )
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="card list-card empty" role="alert">
      <h3>That did not load</h3>
      <p className="muted">{message}</p>
      <div className="row">
        <button type="button" className="btn btn-secondary" onClick={onRetry}>Retry</button>
      </div>
    </div>
  )
}

export function Skeleton({ label }) {
  return (
    <div className="card list-card skeleton" role="status" aria-label={label}>
      <i /><i /><i />
    </div>
  )
}

/* A dialog that takes focus, closes on Escape and gives focus back. */
export function Modal({ label, onClose, narrow, children }) {
  const ref = useRef(null)
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    const before = document.activeElement
    ref.current?.focus()
    const onKey = (e) => {
      if (e.key === 'Escape') close.current()
      if (e.key !== 'Tab') return
      const items = [...ref.current.querySelectorAll('button:not(:disabled), input, textarea, select')].filter((el) => el.offsetParent)
      const first = items[0]
      const last = items[items.length - 1]
      if (e.shiftKey && (document.activeElement === first || document.activeElement === ref.current)) {
        e.preventDefault()
        last?.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault()
        first?.focus()
      }
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      before?.focus?.()
    }
  }, [])
  return (
    <div className="modal-overlay">
      <div className={`modal card ${narrow ? 'narrow' : ''}`} role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} ref={ref}>
        {children}
      </div>
    </div>
  )
}
