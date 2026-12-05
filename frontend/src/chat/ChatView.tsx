import { useEffect, useRef, useState } from 'react'
import { call } from '../bridge/bridge'
import { Banner } from '../components/ui'
import { useApp } from '../stores/app'

const MODEL_LABEL: Record<string, string> = { ready: 'Local model ready', loading: 'Loading model…', no_model: 'Simple replies (no model set)', error: 'Model error – simple replies', cloud: 'Cloud (opt-in)' }

export function ChatView() {
  const { chat, snap, character, send } = useApp()
  const [text, setText] = useState('')
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { end.current?.scrollIntoView?.({ behavior: 'smooth' }) }, [chat.messages.length, chat.streaming])
  const model = snap?.model
  const submit = (e: React.FormEvent) => { e.preventDefault(); if (!text.trim() || chat.generating) return; send(text); setText('') }
  return (
    <div className="win">
      <header className="win-head">
        <h2>Chat with {character?.name ?? 'your pet'}</h2>
        <span className="tag" data-testid="model-state">{MODEL_LABEL[model?.state ?? 'no_model']}</span>
        <button className="btn small" onClick={() => call('chat_clear').then(() => useApp.setState(s => ({ chat: { ...s.chat, messages: [] } })))}>Clear</button>
      </header>
      {model?.state === 'no_model' && <div style={{ padding: '10px 14px 0' }}><Banner>Replies use a tiny built-in rule set until you choose a local GGUF model in Settings → Chat model.</Banner></div>}
      {model?.state === 'error' && <div style={{ padding: '10px 14px 0' }}><Banner kind="bad">{model.error}</Banner></div>}
      {chat.pendingMemory && (
        <div style={{ padding: '10px 14px 0' }}><Banner kind="info">Remember “{chat.pendingMemory}”? &nbsp;
          <button className="btn small primary" onClick={() => { call('confirm_memory', true); useApp.setState(s => ({ chat: { ...s.chat, pendingMemory: null } })) }}>Yes, remember</button>{' '}
          <button className="btn small" onClick={() => { call('confirm_memory', false); useApp.setState(s => ({ chat: { ...s.chat, pendingMemory: null } })) }}>No</button></Banner></div>
      )}
      <div className="chat-log" role="log" aria-live="polite">
        {chat.messages.length === 0 && !chat.streaming && <p className="muted" style={{ textAlign: 'center', marginTop: 40 }}>Say hi! Chat history is saved locally and stays when you switch characters.</p>}
        {chat.messages.map((m, i) => <div key={i} className={`msg ${m.role}`}>{m.content}</div>)}
        {chat.generating && <div className="msg assistant" data-testid="streaming">{chat.streaming || <span className="dots"><span /><span /><span /></span>}</div>}
        {chat.error && <Banner kind="bad">{chat.error}</Banner>}
        <div ref={end} />
      </div>
      <form className="chat-input" onSubmit={submit}>
        <input value={text} onChange={e => setText(e.target.value)} placeholder="Message your pet…" aria-label="Message" autoFocus maxLength={2000} />
        {chat.generating
          ? <button type="button" className="btn danger" onClick={() => call('chat_cancel')}>Stop</button>
          : <button type="submit" className="btn primary" disabled={!text.trim()}>Send</button>}
      </form>
    </div>
  )
}
