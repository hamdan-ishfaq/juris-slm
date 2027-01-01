import { useEffect, useState } from 'react'
import { LAW_PROMPTS } from '../constants/prompts'
import SourcePanel from './SourcePanel'
import { renderAnswer } from '../lib/utils.jsx'
import { verificationText } from '../lib/verification'
import { PageHeader } from '../ui'

const LABELS = {
  llm: 'Answer',
  extractive: 'Quoted from the sources',
  refused: 'No answer given',
}

// Where an answer is on its way: draft, being checked, checked.
function Steps({ at }) {
  return (
    <ol className="steps" aria-label="Progress of this answer">
      {['Draft', 'Checking', 'Checked'].map((name, i) => (
        <li key={name} className={i === at ? 'now' : i < at ? 'done' : ''} aria-current={i === at ? 'step' : undefined}>{name}</li>
      ))}
    </ol>
  )
}

export default function ChatView({
  message, setMessage, answer, answerMode, draftReplaced, cacheMatch, support, checking, sources, busy, busyNote, lang,
  threads, threadId, setThreadId, onSend, onFeedback, onExport, onExportMd, lowConfidence,
  useHyde, setUseHyde, useLawCorpus, setUseLawCorpus, chatHistory, brandName, failed,
}) {
  const [active, setActive] = useState(null)
  const [sheet, setSheet] = useState(false)
  const [rated, setRated] = useState('')

  useEffect(() => {
    setActive(null)
    setSheet(false)
    setRated('')
  }, [answer === '', sources])

  const send = () => {
    if (!message.trim() || busy) return
    onSend()
  }
  const cite = (i) => {
    setActive(i)
    setSheet(true)
  }
  const empty = !answer && !busy && !chatHistory?.length
  const refused = answerMode === 'refused'

  return (
    <>
      <PageHeader title="Research" lead="Ask about the law or your own documents, then check the answer against its sources.">
        <label className="field">
          <span>Conversation</span>
          <select value={threadId} onChange={(e) => setThreadId(e.target.value)}>
            <option value="">New conversation</option>
            {threads.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
          </select>
        </label>
      </PageHeader>
      <div className="split">
        <div className="chat-main">
          {chatHistory?.map((m, i) => (
            <div key={i} className={`bubble ${m.role === 'user' ? 'bubble-user' : 'card reading'}`}>
              <span className="bubble-label">{m.role === 'user' ? 'You' : (brandName || 'JurisGuard')}</span>
              <div className="answer-body">{m.role === 'user' ? m.content : renderAnswer(m.content)}</div>
            </div>
          ))}

          {empty && (
            <div className="card reading">
              <h2>Research assistant</h2>
              <p>Ask about the GDPR, the German Civil Code (BGB), the German data protection act (BDSG) or the EU AI Act. Pick a question or write your own below.</p>
              <div className="choices">
                {LAW_PROMPTS.map((p) => (
                  <button key={p.label} type="button" className="choice" onClick={() => setMessage((lang === 'de' ? '[DE] ' : '') + p.text)}>
                    {p.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {busy && !answer && (
            <div className="card reading bubble">
              <Steps at={0} />
              <span className="bubble-label">{brandName || 'JurisGuard'}</span>
              <p className="muted" data-testid="busy-note" role="status">
                <span className="spinner" aria-hidden="true" /> {busyNote || 'Searching your texts, then writing an answer.'}
              </p>
            </div>
          )}

          {busy && answer && (
            <div className="card reading bubble draft" data-testid="draft-answer">
              <Steps at={checking ? 1 : 0} />
              <span className="bubble-label">{checking ? 'Draft, now checking it against the sources…' : 'Draft, not yet checked'}</span>
              <div className="answer-body muted">{renderAnswer(answer)}</div>
            </div>
          )}

          {failed && !busy && (
            <div className="card reading empty" role="alert">
              <h3>No answer came back</h3>
              <p className="muted">{failed}</p>
              <div className="row"><button type="button" className="btn btn-secondary" onClick={send}>Retry</button></div>
            </div>
          )}

          {answer && !busy && (
            <div className="card reading bubble">
              {!refused && answerMode !== 'stored' && <Steps at={2} />}
              <span className="bubble-label">{LABELS[answerMode] || 'Answer'}</span>
              {lowConfidence && (
                <p className="alert alert-warn">The search found only weak matches. Read the sources before relying on this answer.</p>
              )}
              {draftReplaced && <p className="alert alert-warn">The checks changed the draft, so this answer replaces it.</p>}
              {cacheMatch && (
                <p className="alert alert-warn" data-testid="cache-match-note">
                  Reused answer to a similar earlier question: “{cacheMatch.question}”. Same cited provisions; not regenerated
                  for your wording.
                </p>
              )}
              <div className="answer-body">{renderAnswer(answer, cite, sources.length)}</div>
              {sources.length > 0 && (
                <button type="button" className="btn btn-secondary btn-sm sources-open" onClick={() => setSheet(true)}>
                  See sources ({sources.length})
                </button>
              )}
              <p className="answer-note muted" data-testid="verification-note">
                {refused ? 'No answer was written, so there was nothing to check.' : verificationText(support)}
              </p>
              <div className="answer-actions">
                <button type="button" className="btn btn-ghost btn-sm" aria-pressed={rated === 'up'} disabled={Boolean(rated)} onClick={() => { setRated('up'); onFeedback('up') }}>Helpful</button>
                <button type="button" className="btn btn-ghost btn-sm" aria-pressed={rated === 'down'} disabled={Boolean(rated)} onClick={() => { setRated('down'); onFeedback('down') }}>Not helpful</button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={onExport}>Export PDF</button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={onExportMd}>Export text file</button>
              </div>
            </div>
          )}

          <div className="card reading composer">
            <textarea
              value={message}
              aria-label="Your question"
              onChange={(e) => setMessage(e.target.value)}
              placeholder={lang === 'de' ? 'Rechtsfrage stellen…' : 'Ask a legal research question…'}
              rows={2}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  send()
                }
              }}
            />
            <div className="row spread">
              <div className="row">
                <label className="check">
                  <input type="checkbox" checked={useLawCorpus} onChange={() => setUseLawCorpus(!useLawCorpus)} />
                  Search the laws (off: your documents)
                </label>
                <label className="check">
                  <input type="checkbox" checked={useHyde} onChange={() => setUseHyde(!useHyde)} />
                  Wider search (slower)
                </label>
              </div>
              <button type="button" className="btn btn-primary" disabled={busy || !message.trim()} onClick={send}>
                {busy ? <span className="spinner" aria-label="Working" /> : 'Send'}
              </button>
            </div>
          </div>
        </div>
        <SourcePanel sources={sources} query={message} activeIdx={active} onSelect={setActive} open={sheet} onClose={() => setSheet(false)} />
      </div>
    </>
  )
}
