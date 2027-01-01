import { useEffect } from 'react'

export default function Toast({ message, type = 'error', onClose }) {
  // Good news goes away by itself; an error stays until it is dismissed.
  useEffect(() => {
    if (type !== 'success') return undefined
    const id = setTimeout(onClose, 5000)
    return () => clearTimeout(id)
  }, [message, type])

  if (!message) return null
  return (
    <div className={`toast toast-${type}`} role="alert">
      <span>{message}</span>
      <button type="button" className="icon-btn" onClick={onClose} aria-label="Dismiss">×</button>
    </div>
  )
}
