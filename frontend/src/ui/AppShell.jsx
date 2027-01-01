import { useEffect, useState } from 'react'
import { NAV_ITEMS, canSeeNavItem } from '../constants/prompts'
import { CloudWarning, DataLocation, ThemeToggle } from '.'

export default function AppShell({ view, onNavigate, isAdmin, user, branding, lang, setLang, onLogout, children }) {
  const [open, setOpen] = useState(false)
  const visible = NAV_ITEMS.filter((item) => canSeeNavItem(item.id, null, isAdmin))

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  return (
    <>
      <a className="skip-link" href="#main">Skip to the page</a>
      <header className="top-bar">
        <button type="button" className="icon-btn menu-btn" data-tour="menu" aria-label="Menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          <svg width="22" height="22" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M3 6h18M3 12h18M3 18h18" /></svg>
        </button>
        <span className="brand">{branding?.brand_name || 'JurisGuard'}</span>
        <nav className={`nav ${open ? 'open' : ''}`} aria-label="Main">
          {visible.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${view === item.id ? 'active' : ''}`}
              aria-current={view === item.id ? 'page' : undefined}
              data-tour={`nav-${item.id}`}
              onClick={() => { onNavigate(item.id); setOpen(false) }}
            >
              <span>{item.label}</span>
            </button>
          ))}
        </nav>
        <div className="top-right">
          <select value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Query language">
            <option value="en">EN</option>
            <option value="de">DE</option>
          </select>
          <ThemeToggle />
          <button type="button" className="btn btn-ghost btn-sm" onClick={onLogout}>Sign out</button>
        </div>
      </header>
      <main className="page" id="main">
        <div className="page-who">
          <DataLocation location={branding?.model_location} />
          {user && <span className="where-user">{user.email}, {ROLE_NAMES[user.role] || user.role}</span>}
        </div>
        <CloudWarning location={branding?.model_location} />
        {children}
      </main>
    </>
  )
}

export const ROLE_NAMES = { member: 'member', matter_lead: 'matter lead', org_admin: 'administrator', owner: 'owner' }
