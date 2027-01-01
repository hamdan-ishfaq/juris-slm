import { useRef, useState } from 'react'
import sample from '../sample/sample.json'
import { DataLocation, CloudWarning, ThemeToggle } from '../ui'

const NOTE = 'A real answer also says this under it: whether the source supports what it says is not checked.'

function Contract({ quote, markRef }) {
  return sample.text.trim().split('\n\n').map((block) => {
    const [first, ...rest] = block.split('\n')
    const heading = /^\d+\. /.test(first)
    const body = heading ? rest.join('\n') : block
    const at = quote ? body.indexOf(quote) : -1
    return (
      <div key={block}>
        {heading && <h3>{first}</h3>}
        <p>
          {at < 0 ? body : (
            <>
              {body.slice(0, at)}
              <mark ref={markRef} data-testid="highlight">{quote}</mark>
              {body.slice(at + quote.length)}
            </>
          )}
        </p>
      </div>
    )
  })
}

function Sample() {
  const [picked, setPicked] = useState(null)
  const [quote, setQuote] = useState('')
  const markRef = useRef(null)
  const pane = useRef(null)
  const item = picked === null ? null : sample.questions[picked]

  const show = (source) => {
    setQuote(source.quote)
    // After the highlight is drawn: bring it into view inside the contract, then the contract into view on the page.
    requestAnimationFrame(() => {
      const mark = markRef.current
      const box = pane.current
      if (!mark || !box) return
      box.scrollTop += mark.getBoundingClientRect().top - box.getBoundingClientRect().top - box.clientHeight / 3
      box.scrollIntoView({ block: 'nearest' })
      box.focus({ preventScroll: true })
    })
  }

  return (
    <section aria-labelledby="try" className="stack">
      <div>
        <h2 id="try">Try it on a sample</h2>
        <p data-testid="sample-label">
          Sample: the contract is invented and the answers were written in advance. No model is running on this page.
        </p>
      </div>
      <div className="demo">
        <div className="stack">
          <div className="card reading">
            <h3>Pick a question</h3>
            <div className="choices">
              {sample.questions.map((q, i) => (
                <button key={q.question} type="button" className="choice" aria-pressed={picked === i} onClick={() => { setPicked(i); setQuote('') }}>
                  {q.question}
                </button>
              ))}
            </div>
          </div>
          <div className="card reading" aria-live="polite" data-testid="sample-answer">
            {!item && <p className="muted">The answer appears here, with the passage it came from.</p>}
            {item?.answer && (
              <>
                <span className="bubble-label">Stored sample answer</span>
                <p className="answer-body">{item.answer}</p>
                <div className="row">
                  {item.sources.map((s, i) => (
                    <button key={s.quote} type="button" className="btn btn-secondary btn-sm" onClick={() => show(s)}>
                      Show source {i + 1}: {s.section}
                    </button>
                  ))}
                </div>
                <p className="answer-note muted">{NOTE}</p>
              </>
            )}
            {item && !item.answer && (
              <>
                <span className="bubble-label">No answer given</span>
                <blockquote className="alert alert-warn" style={{ margin: '0 0 0.75rem' }}>{sample.refusal}</blockquote>
                <p>The contract says nothing about this, so there is no passage to point to.</p>
                <p className="answer-note muted">
                  That message is what the app shows when its search finds nothing close enough. If the search turns up a near
                  miss, or you ask about one chosen document, it is left to the model to say the text does not cover it. How
                  reliably it does that has not been measured.
                </p>
              </>
            )}
          </div>
        </div>
        <div className="card reading contract" ref={pane} tabIndex={0} role="region" aria-label="Sample contract">
          <Contract quote={quote} markRef={markRef} />
        </div>
      </div>
    </section>
  )
}

export default function StartPage({ email, setEmail, password, setPassword, onLogin, error, loading, branding }) {
  const brand = branding?.brand_name || 'JurisGuard'
  const tagline = branding?.brand_tagline
  const submit = (e) => {
    e.preventDefault()
    onLogin()
  }
  return (
    <>
      <header className="top-bar">
        <span className="brand">{brand}</span>
        <div className="top-right">
          <ThemeToggle />
          <a className="btn btn-secondary btn-sm" href="#sign-in">Sign in</a>
        </div>
      </header>
      <main className="page start">
        <div>
          <h1>Lawyers may not paste client contracts into online AI tools.</h1>
          <p className="lead">
            {brand} is a research assistant the firm runs itself. Ask about a contract or the law, then read the passage each
            answer came from.
          </p>
          <DataLocation location={branding?.model_location} />
        </div>
        <CloudWarning location={branding?.model_location} />
        <Sample />
        <section id="sign-in" className="card reading signin" aria-labelledby="signin-title">
          <h2 id="signin-title">Use your own documents</h2>
          <p className="muted">Sign in with the account your firm's administrator gave you.</p>
          {error && <p className="alert alert-error" role="alert">{error}</p>}
          <form onSubmit={submit}>
            <label className="field">
              <span>Work email</span>
              <input type="email" aria-label="Email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
            </label>
            <label className="field">
              <span>Password</span>
              <input type="password" aria-label="Password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
            </label>
            <button type="submit" className="btn btn-primary btn-block" disabled={loading}>
              {loading ? <span className="spinner" aria-label="Signing in" /> : 'Sign in'}
            </button>
          </form>
        </section>
        {tagline && tagline !== 'V2 · On-Premise' && <p className="muted">{tagline}</p>}
      </main>
    </>
  )
}
