import { useEffect, useState, type ReactNode } from 'react'

export const Card = ({ title, children }: { title?: string; children: ReactNode }) => (
  <section className="card">{title && <h3>{title}</h3>}{children}</section>
)
export const Banner = ({ kind = 'info', children }: { kind?: 'info' | 'warn' | 'bad' | 'good'; children: ReactNode }) => <div className={`banner ${kind}`} role="status">{children}</div>

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} className="toggle" onClick={() => onChange(!checked)} />
}
export function ToggleRow({ label, hint, checked, onChange }: { label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return <div className="row"><label>{label}{hint && <div className="muted">{hint}</div>}</label><Toggle checked={checked} onChange={onChange} label={label} /></div>
}

/** Commits on blur/Enter so typing "1" on the way to "15" doesn't fire a settings update per keystroke. */
export function NumberRow({ label, hint, value, min, max, step = 1, onCommit }: { label: string; hint?: string; value: number; min: number; max: number; step?: number; onCommit: (v: number) => void }) {
  const [text, setText] = useState(String(value))
  useEffect(() => setText(String(value)), [value])
  const commit = () => { const n = Number(text); if (Number.isFinite(n)) onCommit(Math.min(max, Math.max(min, n))); else setText(String(value)) }
  return (
    <div className="row"><label htmlFor={label}>{label}{hint && <div className="muted">{hint}</div>}</label>
      <input id={label} type="number" min={min} max={max} step={step} value={text} onChange={e => setText(e.target.value)} onBlur={commit} onKeyDown={e => e.key === 'Enter' && commit()} /></div>
  )
}
export function SliderRow({ label, value, min = 0, max = 1, step = 0.05, onChange, fmt }: { label: string; value: number; min?: number; max?: number; step?: number; onChange: (v: number) => void; fmt?: (v: number) => string }) {
  return <div className="row"><label htmlFor={label}>{label}</label><input id={label} type="range" {...{ min, max, step }} value={value} onChange={e => onChange(Number(e.target.value))} /><span className="muted" style={{ width: 44 }}>{fmt ? fmt(value) : value}</span></div>
}
export function TimeRow({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return <div className="row"><label htmlFor={label}>{label}</label><input id={label} type="time" value={value} onChange={e => e.target.value && onChange(e.target.value)} /></div>
}
export function SelectRow({ label, value, options, onChange }: { label: string; value: string; options: string[]; onChange: (v: string) => void }) {
  return <div className="row"><label htmlFor={label}>{label}</label><select id={label} value={value} onChange={e => onChange(e.target.value)}>{options.map(o => <option key={o}>{o}</option>)}</select></div>
}
