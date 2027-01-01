import { useEffect, useState } from 'react'
import { LAW_PROMPTS } from '../constants/prompts'
import SourcePanel from './SourcePanel'
import { renderAnswer } from '../lib/utils.jsx'

// What was and was not checked, in plain words.
function verificationText(support) {
  const checked = 'Checked: cited articles appear in the sources, and the answer is on their topic.'
  if (support?.status === 'checked' && support.statements.length) {
    const marked = support.flagged ? `${support.flagged} of ${support.statements.length} statements are marked` : 'no statement is marked'
    return `${checked} A small model also compared each statement with its cited passage: ${marked}. It misses most errors and marks some correct statements, so it does not show that the sources support the answer.`
  }
  const reason = support?.note ? ` ${support.note}` : ''
  return `${checked} Not checked: whether the sources support what it says.${reason}`
}

export default function ChatView({
  message,
  setMessage,
  answer,
  draftReplaced,
  cacheMatch,
  support,
  checking,
  sources,
  busy,
  busyNote,
  lang,
  threads,
  threadId,
  setThreadId,
  onSend,
  onFeedback,
  onExport,
  onExportMd,
  lowConfidence,
  useHyde,
  setUseHyde,
  useLawCorpus,
  setUseLawCorpus,
  chatHistory,
  brandName,
}) {
  const [activeSource, setActiveSource] = useState(0)

  const handleSend = async () => {
    if (!message.trim() || busy) return
    await onSend()
  }

  const applyPrompt = (text) => {
    const prefix = lang === 'de' ? '[DE] ' : ''
    setMessage(prefix + text)
  }

  return (
    <div className="chat-layout">
      <div className="chat-main">
        <div className="chat-toolbar">
          <select className="select-compact" value={threadId} onChange={(e) => setThreadId(e.target.value)}>
            <option value="">New conversation</option>
            {threads.map((t) => (
              <option key={t.id} value={t.id}>{t.title}</option>
            ))}
          </select>
          <button type="button" className={`chip ${useHyde ? 'chip-active' : ''}`} onClick={() => setUseHyde(!useHyde)}>HyDE</button>
          <button type="button" className={`chip chip-teal ${useLawCorpus ? 'chip-active' : ''}`} onClick={() => setUseLawCorpus(!useLawCorpus)}>Law corpus</button>
        </div>

        <div className="chat-scroll">
          {chatHistory?.map((m, idx) => (
            <div key={idx} className={`bubble bubble-${m.role === 'user' ? 'user' : 'assistant'} animate-fade-up`}>
              <span className="bubble-label">{m.role === 'user' ? 'You' : (brandName || 'JurisGuard')}</span>
              <div className="answer-body">{m.role === 'user' ? m.content : renderAnswer(m.content)}</div>
            </div>
          ))}

          {!answer && !busy && !chatHistory?.length && (
            <div className="welcome animate-fade">
              <h2>Research assistant</h2>
              <p>Ask about GDPR, BGB, BDSG, or EU AI Act. Answers come from your indexed corpus, with the sources shown so you can check them.</p>
              <div className="prompt-grid">
                {LAW_PROMPTS.map((p, i) => (
                  <button
                    key={p.label}
                    type="button"
                    className="prompt-chip animate-fade-up"
                    style={{ animationDelay: `${i * 50}ms` }}
                    onClick={() => applyPrompt(p.text)}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {busy && !answer && (
            <div className="bubble bubble-assistant loading animate-fade">
              <span className="bubble-label">{brandName || 'JurisGuard'}</span>
              <div className="typing"><span /><span /><span /></div>
              <p className="muted" data-testid="busy-note">{busyNote || 'Retrieving · reranking · generating…'}</p>
            </div>
          )}

          {busy && answer && (
            <div className="bubble bubble-assistant animate-fade" data-testid="draft-answer">
              <span className="bubble-label">{checking ? 'Draft, now checking it against the sources…' : 'Draft, not yet checked'}</span>
              <div className="answer-body muted">{renderAnswer(answer)}</div>
            </div>
          )}

          {answer && !busy && (
            <div className="bubble bubble-assistant animate-fade-up">
              <span className="bubble-label">Answer</span>
              {lowConfidence && (
                <div className="alert alert-warn">
                  Low retrieval confidence — verify citations before relying on this response.
                </div>
              )}
              {draftReplaced && (
                <div className="alert alert-warn">The checks changed the draft, so this answer replaces it.</div>
              )}
              {cacheMatch && (
                <p className="alert alert-warn" data-testid="cache-match-note">
                  Reused answer to a similar earlier question: “{cacheMatch.question}”. Same cited provisions; not regenerated
                  for your wording.
                </p>
              )}
              <div className="answer-body">{renderAnswer(answer)}</div>
              <p className="answer-note muted" data-testid="verification-note">
                {verificationText(support)}
              </p>
              <div className="answer-actions">
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => onFeedback('up')}>Helpful</button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => onFeedback('down')}>Not helpful</button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={onExport}>Export PDF</button>
                <button type="button" className="btn btn-ghost btn-sm" onClick={onExportMd}>Export MD</button>
              </div>
            </div>
          )}
        </div>

        <div className="composer">
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder={lang === 'de' ? 'Rechtsfrage stellen…' : 'Ask a legal research question…'}
            rows={2}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                handleSend()
              }
            }}
          />
          <button type="button" className="btn btn-primary" disabled={busy || !message.trim()} onClick={handleSend}>
            {busy ? <span className="spinner" /> : 'Send'}
          </button>
        </div>
      </div>

      <SourcePanel sources={sources} query={message} activeIdx={activeSource} onSelect={setActiveSource} />
    </div>
  )
}
