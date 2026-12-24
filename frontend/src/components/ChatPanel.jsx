import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Mic,
  Send,
  Sparkles,
  Trash2,
  Wrench,
} from 'lucide-react'

function renderFormattedText(text) {
  if (!text) return null
  // Safe React rendering for **bold** segments (no dangerouslySetInnerHTML)
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={i}>{part.slice(2, -2)}</strong>
    }
    return <React.Fragment key={i}>{part}</React.Fragment>
  })
}

function ToolTraceItem({ call }) {
  const [open, setOpen] = useState(false)
  return (
    <div className={`trace-item ${call.error ? 'err' : ''}`}>
      <div className="trace-head" onClick={() => setOpen((o) => !o)}>
        <span className="trace-name">
          {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          <Wrench size={12} />
          {call.name}
        </span>
        <span style={{ color: '#6e717c', fontWeight: 600 }}>
          {call.duration_ms != null ? `${call.duration_ms}ms` : 'running...'}
        </span>
      </div>
      {call.summary && <div className="trace-summary">{call.summary}</div>}
      {open && (
        <div className="trace-args">
          {JSON.stringify(
            {
              arguments: call.arguments || {},
              summary: call.summary || 'Pending...',
              transport: call.transport || 'local',
              error: Boolean(call.error),
            },
            null,
            2
          )}
        </div>
      )}
    </div>
  )
}

function PreviewCard({ preview, onConfirm, onCancel, disabled }) {
  const hv = preview.requires_high_value_confirmation
  return (
    <div className={`preview-card ${hv ? 'hv' : ''}`}>
      <h4>
        <span>{hv ? 'High-Value Order Check' : 'Order Preview Ready'}</span>
        <span className="preview-code">{preview.confirmation_id}</span>
      </h4>
      <div className="preview-meta">
        <strong>{preview.restaurant?.name}</strong> · {preview.item_count} item(s) ·{' '}
        <strong>₹{Math.round(preview.total)}</strong> · ~{preview.eta_minutes} min
        <br />
        Deliver to: {preview.delivery_address}
      </div>
      {hv && (
        <div className="warn-banner">
          <AlertTriangle size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
          Total exceeds ₹{preview.high_value_threshold_inr}. Please explicitly re-confirm before ordering.
        </div>
      )}
      <div className="preview-actions">
        <button
          type="button"
          className="btn btn-primary btn-sm"
          disabled={disabled}
          onClick={() => onConfirm(preview)}
        >
          <CheckCircle2 size={14} /> {hv ? 'Yes, Re-confirm Order' : 'Yes, Place Order'}
        </button>
        <button type="button" className="btn btn-sm" disabled={disabled} onClick={onCancel}>
          Cancel / Edit
        </button>
      </div>
    </div>
  )
}

export default function ChatPanel({
  messages,
  streaming,
  suggestions,
  agentInfo,
  onSend,
  onClear,
  onConfirmPreview,
}) {
  const [input, setInput] = useState('')
  const [recording, setRecording] = useState(false)
  const endRef = useRef(null)
  const recognitionRef = useRef(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streaming])

  const submit = (e) => {
    e.preventDefault()
    const trimmed = input.trim()
    if (!trimmed || streaming) return
    setInput('')
    onSend(trimmed)
  }

  const toggleVoice = () => {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SpeechRec) {
      alert('Voice input is not supported in this browser.')
      return
    }
    if (recording && recognitionRef.current) {
      recognitionRef.current.stop()
      setRecording(false)
      return
    }
    const rec = new SpeechRec()
    rec.lang = 'en-IN'
    rec.interimResults = false
    rec.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || ''
      if (transcript) setInput(transcript)
      setRecording(false)
    }
    rec.onerror = () => setRecording(false)
    rec.onend = () => setRecording(false)
    recognitionRef.current = rec
    setRecording(true)
    rec.start()
  }

  const promptChips = suggestions?.suggested_prompts?.length
    ? suggestions.suggested_prompts
    : [
        'Find vegetarian restaurants under ₹300',
        'Order something spicy under ₹300 that arrives in 30 minutes',
        'Light dinner without allergens',
        'Show my cart',
      ]

  return (
    <section className="panel chat-panel">
      <div className="panel-header">
        <h2>
          <span
            style={{
              width: 28,
              height: 28,
              borderRadius: 9,
              background: 'linear-gradient(135deg, #e23744, #ff8a3d)',
              color: '#fff',
              display: 'inline-grid',
              placeItems: 'center',
            }}
          >
            <Sparkles size={14} />
          </span>
          Genie AI Chat
          {agentInfo?.provider && (
            <span className="pill pill-red" style={{ fontSize: 11, padding: '2px 9px' }}>
              {agentInfo.provider} · {agentInfo.model}
            </span>
          )}
        </h2>
        <button type="button" className="btn btn-sm" onClick={onClear} disabled={streaming}>
          <Trash2 size={13} /> Clear
        </button>
      </div>

      <div className="chat-messages">
        {messages.length === 0 ? (
          <div className="empty-state">
            <div className="empty-state-icon">
              <Sparkles size={28} />
            </div>
            <h3>What are you craving today?</h3>
            <p>
              Ask Genie in English or Hinglish. Watch every authenticated MCP tool call live, get safe
              allergen-checked options, and always confirm before any order is placed.
            </p>
            <div className="chips">
              {promptChips.map((chip) => (
                <button
                  key={chip}
                  type="button"
                  className="chip"
                  onClick={() => onSend(chip)}
                >
                  {chip}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg, idx) => (
            <div key={msg.id || idx} className={`msg-row ${msg.role}`}>
              {msg.tool_calls?.length > 0 && (
                <div className="trace-list">
                  {msg.tool_calls.map((tc, tIdx) => (
                    <ToolTraceItem key={`${tc.name}-${tIdx}`} call={tc} />
                  ))}
                </div>
              )}
              {(msg.content || (msg.role === 'assistant' && streaming && idx === messages.length - 1)) && (
                <div className="bubble">
                  {msg.content ? renderFormattedText(msg.content) : 'Thinking...'}
                </div>
              )}
              {msg.preview && (
                <PreviewCard
                  preview={msg.preview}
                  disabled={streaming}
                  onConfirm={onConfirmPreview}
                  onCancel={() => onSend('I want to change the dish or quantity.')}
                />
              )}
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>

      <form className="chat-composer" onSubmit={submit}>
        <button
          type="button"
          className={`icon-btn ${recording ? 'recording' : ''}`}
          onClick={toggleVoice}
          title="Voice input"
          disabled={streaming}
        >
          <Mic size={17} />
        </button>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Try: 'Find veg restaurants under ₹300' or 'add Rasmalai'..."
          disabled={streaming}
        />
        <button type="submit" className="btn btn-primary" disabled={streaming || !input.trim()}>
          <Send size={15} /> Send
        </button>
      </form>
    </section>
  )
}
