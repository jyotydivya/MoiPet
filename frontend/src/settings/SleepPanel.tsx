import { useEffect, useState } from 'react'
import { call } from '../bridge/bridge'
import { Banner, Card, NumberRow, SelectRow, SliderRow, TimeRow, ToggleRow } from '../components/ui'
import { useApp } from '../stores/app'

const hms = (s: number) => `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}m`

export function SleepPanel() {
  const { snap, patchSettings } = useApp()
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [])
  if (!snap) return null
  const sl = snap.settings.sleep, st = snap.sleep
  const set = (p: Record<string, unknown>) => patchSettings({ sleep: p })
  const left = st.state === 'sleeping' ? Math.max(0, st.wake_ts - now / 1000) : 0
  return (
    <>
      {st.state === 'sleeping' && <Banner kind="info">Sleeping. Wake-up alarm in <b>{hms(left)}</b>. Reminders are paused{sl.camera_during_sleep ? '' : ' and the camera is off'}.</Banner>}
      {st.state === 'ringing' && <Banner kind="warn">⏰ Wake-up alarm is ringing (intensity {st.level}/4).</Banner>}
      <Card title="Sleep mode">
        <p className="muted">Manual sleep mode never starts on its own – being idle is not treated as sleeping.</p>
        <TimeRow label="Wake me at" value={sl.wake_time} onChange={v => set({ wake_time: v })} />
        <div className="row">
          {st.state === 'awake'
            ? <button className="btn primary" onClick={() => call('sleep_start', sl.wake_time)}>Go to sleep</button>
            : <>
              <button className="btn" onClick={() => call('sleep_snooze')}>Snooze {sl.snooze_min} min</button>
              <button className="btn danger" onClick={() => call('sleep_cancel')}>{st.state === 'ringing' ? "I'm awake" : 'Cancel sleep'}</button></>}
        </div>
      </Card>
      <Card title="Alarm">
        <SelectRow label="Alarm sound" value={sl.alarm_sound} options={snap.sounds} onChange={v => set({ alarm_sound: v })} />
        <SliderRow label="Alarm volume" value={sl.alarm_volume} onChange={v => set({ alarm_volume: v })} fmt={v => `${Math.round(v * 100)}%`} />
        <ToggleRow label="Bark/meow as the alarm gets louder" checked={sl.bark_enabled} onChange={v => set({ bark_enabled: v })} />
        <ToggleRow label="Gradually increase intensity" checked={sl.escalate} onChange={v => set({ escalate: v })} />
        <NumberRow label="Snooze length (minutes)" value={sl.snooze_min} min={1} max={60} onCommit={v => set({ snooze_min: v })} />
        <ToggleRow label="Keep camera monitoring on while sleeping" hint="Off by default: the camera stops when sleep starts." checked={sl.camera_during_sleep} onChange={v => set({ camera_during_sleep: v })} />
        <div className="row"><button className="btn" onClick={() => call('play_test_sound', sl.alarm_sound)}>Test alarm sound</button></div>
      </Card>
    </>
  )
}
