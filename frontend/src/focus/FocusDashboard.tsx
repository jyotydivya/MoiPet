import { useEffect, useState } from 'react'
import { motion } from 'framer-motion'
import { call } from '../bridge/bridge'
import { Banner, Card } from '../components/ui'
import { useApp } from '../stores/app'

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const LABEL = { idle: 'Ready', focus: 'Focus', break: 'Short break', long_break: 'Long break' } as const

export function FocusDashboard() {
  const focus = useApp(s => s.snap?.focus)
  const [history, setHistory] = useState<any[]>([])
  useEffect(() => { call<any>('focus_state').then(r => setHistory(r.history ?? [])).catch(() => {}) }, [focus?.stats.completed_total, focus?.phase])
  if (!focus) return null
  const R = 92, C = 2 * Math.PI * R
  const progress = focus.phase === 'idle' || !focus.planned_s ? 0 : 1 - focus.remaining_s / focus.planned_s
  const color = focus.phase === 'focus' ? 'var(--accent)' : 'var(--good)'
  return (
    <Card title="Focus dashboard">
      {focus.note && <Banner kind="info">{focus.note}</Banner>}
      <div className="focus-ring" role="timer" aria-label={`${LABEL[focus.phase]} ${fmt(focus.remaining_s)}`}>
        <svg width="220" height="220" viewBox="0 0 220 220">
          <circle cx="110" cy="110" r={R} fill="none" stroke="#f3e6df" strokeWidth="12" />
          <motion.circle cx="110" cy="110" r={R} fill="none" stroke={color} strokeWidth="12" strokeLinecap="round" strokeDasharray={C}
            animate={{ strokeDashoffset: C * (1 - progress) }} transition={{ duration: 0.6 }} transform="rotate(-90 110 110)" />
        </svg>
        <div className="time" data-testid="focus-time">{focus.phase === 'idle' ? '--:--' : fmt(focus.remaining_s)}<small>{LABEL[focus.phase]}{focus.phase !== 'idle' && !focus.running ? ' · paused' : ''}</small></div>
      </div>
      <div className="row" style={{ justifyContent: 'center' }}>
        {focus.phase === 'idle' && <button className="btn primary" onClick={() => call('focus_start')}>Start focus</button>}
        {focus.phase !== 'idle' && focus.running && <button className="btn" onClick={() => call('focus_pause')}>Pause</button>}
        {focus.phase !== 'idle' && !focus.running && <button className="btn primary" onClick={() => call('focus_resume')}>Resume</button>}
        {focus.phase !== 'idle' && <button className="btn" onClick={() => call('focus_skip')}>Skip</button>}
        {focus.phase !== 'idle' && <button className="btn danger" onClick={() => call('focus_stop')}>Stop</button>}
      </div>
      <div className="stats" style={{ margin: '14px 0' }}>
        <div className="stat"><b>{focus.stats.completed_today}</b><span className="muted">sessions today</span></div>
        <div className="stat"><b>{focus.stats.minutes_today}</b><span className="muted">focus min today</span></div>
        <div className="stat"><b>{focus.stats.completed_total}</b><span className="muted">sessions total</span></div>
      </div>
      {history.length > 0 && (
        <table className="hist"><tbody>{history.slice(0, 6).map(h => (
          <tr key={h.id}><td>{new Date(h.started_ts * 1000).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</td><td>{h.kind}</td><td>{Math.round(h.planned_s / 60)} min</td><td>{h.ended_ts ? (h.completed ? '✓ done' : 'stopped') : 'in progress'}</td></tr>
        ))}</tbody></table>
      )}
    </Card>
  )
}
