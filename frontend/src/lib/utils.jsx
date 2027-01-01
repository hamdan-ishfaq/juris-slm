export function highlightSnippet(text, query) {
  if (!text || !query) return text
  const words = query.split(/\s+/).filter((w) => w.length > 3).slice(0, 5)
  if (!words.length) return text
  const lowerWords = new Set(words.map((w) => w.toLowerCase()))
  const escaped = words.map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const pattern = new RegExp(`(${escaped.join('|')})`, 'gi')
  const parts = text.split(pattern)
  return parts.map((part, i) =>
    lowerWords.has(part.toLowerCase()) ? <mark key={i}>{part}</mark> : <span key={i}>{part}</span>
  )
}

// The search engine's own score, put into words. No score, no claim.
export function matchLevel(score) {
  if (score == null) return ''
  if (score >= 0) return 'Close match'
  return score >= -2 ? 'Partial match' : 'Weak match'
}

export function formatDate(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  } catch {
    return iso
  }
}

/**
 * The model's **bold** markers become bold text and, when onCite is given, a [n] that names a source becomes a button.
 * Everything else stays plain text (no HTML is interpreted).
 */
export function renderAnswer(text, onCite, count = 0) {
  if (!text) return text
  return text.split(/(\*\*[^*\n]+\*\*|\[\d{1,2}\])/g).map((part, i) => {
    if (part.length > 4 && part.startsWith('**') && part.endsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>
    const n = /^\[(\d{1,2})\]$/.exec(part)?.[1]
    if (onCite && n && n >= 1 && n <= count) {
      return <button key={i} type="button" className="cite" aria-label={`Open source ${n}`} onClick={() => onCite(n - 1)}>{part}</button>
    }
    return part
  })
}
