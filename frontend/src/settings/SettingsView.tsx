import { useEffect, useState, type ReactNode } from 'react'
import { call } from '../bridge/bridge'
import { Banner, Card, NumberRow, SelectRow, SliderRow, TimeRow, Toggle, ToggleRow } from '../components/ui'
import { useApp } from '../stores/app'
import { CharacterLibrary } from './CharacterLibrary'
import { FocusDashboard } from '../focus/FocusDashboard'
import { SleepPanel } from './SleepPanel'
import type { Settings } from '../bridge/types'

export const TABS = ['Characters', 'Focus', 'Sleep', 'Camera', 'Chat model', 'Sound', 'Behaviour', 'General', 'Privacy'] as const
export type Tab = (typeof TABS)[number]

type Patch = (p: Record<string, unknown>) => void

function useSave() {
  const patchSettings = useApp(s => s.patchSettings)
  const [err, setErr] = useState('')
  const patch: Patch = p => { patchSettings(p).then(r => setErr(r.ok ? '' : (r.error ?? 'Invalid value'))) }
  return { patch, err }
}

export function SettingsView({ initialTab = 'Characters' }: { initialTab?: Tab }) {
  const [tab, setTab] = useState<Tab>(initialTab)
  const snap = useApp(s => s.snap)
  const { patch, err } = useSave()
  if (!snap) return <div className="win"><p className="muted" style={{ padding: 20 }}>Loading…</p></div>
  const s = snap.settings
  const body: Record<Tab, ReactNode> = {
    Characters: <CharacterLibrary />,
    Focus: <FocusTab s={s} patch={patch} />,
    Sleep: <SleepPanel />,
    Camera: <CameraTab s={s} patch={patch} />,
    'Chat model': <ModelTab s={s} patch={patch} />,
    Sound: <SoundTab s={s} patch={patch} />,
    Behaviour: <BehaviourTab s={s} patch={patch} />,
    General: <GeneralTab s={s} patch={patch} />,
    Privacy: <PrivacyTab />,
  }
  return (
    <div className="win">
      <div className="settings" style={{ flex: 1, minHeight: 0 }}>
        <nav className="nav" aria-label="Settings sections">
          <h2 style={{ padding: '4px 12px 12px', fontSize: 17 }}>MoiPet</h2>
          {TABS.map(t => <button key={t} aria-current={t === tab} onClick={() => setTab(t)}>{t}</button>)}
        </nav>
        <main className="content">
          {err && <Banner kind="bad">{err}</Banner>}
          {body[tab]}
        </main>
      </div>
    </div>
  )
}

type P = { s: Settings; patch: Patch }

function FocusTab({ s, patch }: P) {
  return (
    <>
      <FocusDashboard />
      <Card title="Pomodoro settings">
        <NumberRow label="Focus (minutes)" value={s.focus.focus_min} min={1} max={240} onCommit={v => patch({ focus: { focus_min: v } })} />
        <NumberRow label="Break (minutes)" value={s.focus.break_min} min={1} max={60} onCommit={v => patch({ focus: { break_min: v } })} />
        <NumberRow label="Long break (minutes)" value={s.focus.long_break_min} min={1} max={120} onCommit={v => patch({ focus: { long_break_min: v } })} />
        <NumberRow label="Sessions before long break" value={s.focus.sessions_before_long_break} min={2} max={12} onCommit={v => patch({ focus: { sessions_before_long_break: v } })} />
        <ToggleRow label="Start the next session automatically" checked={s.focus.auto_start_next} onChange={v => patch({ focus: { auto_start_next: v } })} />
        <ToggleRow label="Nudge me if I go idle during focus" hint="A quiet bubble only – no sound unless you allow focus sounds." checked={s.focus.idle_nudge_in_focus} onChange={v => patch({ focus: { idle_nudge_in_focus: v } })} />
      </Card>
    </>
  )
}

function CameraTab({ s, patch }: P) {
  const { snap, camMetrics } = useApp()
  const [msg, setMsg] = useState('')
  const cam = snap!.camera
  const c = s.camera
  const enable = async (on: boolean) => {
    if (on && !c.consent_given) {
      const okc = window.confirm('MoiPet will use your webcam to estimate drowsiness from eye openness.\n\n• Frames are processed on this PC only\n• Nothing is recorded, saved or uploaded\n• A "Camera on" indicator is always visible\n\nTurn camera monitoring on?')
      if (!okc) return
      const r = await call<any>('camera_enable', true, true); setMsg(r.ok ? '' : r.error); return
    }
    const r = await call<any>('camera_enable', on, c.consent_given); setMsg(r.ok ? '' : r.error)
  }
  const running = cam.state === 'running'
  return (
    <>
      <Banner kind="info">This is a drowsiness <b>estimate</b> based on eye openness. It is not a medical or validated sleep detector, and it can be wrong (glasses, lighting, camera angle).</Banner>
      <Card title="Camera drowsiness monitoring">
        <div className="row"><label>Enable camera monitoring<div className="muted">Off by default. Needs your explicit permission.</div></label><Toggle checked={c.enabled} onChange={enable} label="Enable camera monitoring" /></div>
        <div className="row"><label>Status</label><span data-testid="camera-state" className="tag">{cam.state}</span></div>
        {cam.message && <Banner kind={cam.state === 'running' ? 'info' : 'warn'}>{cam.message}</Banner>}
        {msg && <Banner kind="bad">{msg}</Banner>}
        {!cam.face_model && <Banner kind="warn">The face landmark model (3.7 MB) isn't installed. <button className="btn small" onClick={async () => { const r = await call<any>('download_face_model'); setMsg(r.ok ? '' : r.error); call('get_state').then(st => useApp.setState({ snap: st })) }}>Download it (one-time, from Google storage)</button></Banner>}
        {running && camMetrics && (
          <div style={{ margin: '8px 0' }}>
            <div className="muted">Eye openness {camMetrics.ear ?? '—'} (closed below {camMetrics.threshold}) · face confidence {Math.round(camMetrics.confidence * 100)}% · status: {camMetrics.status}</div>
            <div className="meter"><div style={{ width: `${Math.min(100, ((camMetrics.ear ?? 0) / 0.4) * 100)}%`, background: camMetrics.status === 'closed' ? 'var(--bad)' : 'var(--good)' }} /></div>
          </div>
        )}
        <div className="row"><button className="btn" disabled={!running} onClick={async () => { const r = await call<any>('camera_calibrate'); setMsg(r.ok ? '' : r.error) }}>Calibrate (look at the screen)</button>
          <button className="btn" disabled={!cam.calibrated} onClick={() => call('camera_reset_calibration')}>Reset calibration</button><span className="muted">{cam.calibrated ? `Calibrated (baseline ${c.ear_open_baseline})` : 'Using default threshold'}</span></div>
      </Card>
      <Card title="Detection thresholds">
        <NumberRow label="Camera index" value={c.device_index} min={0} max={9} onCommit={v => patch({ camera: { device_index: v } })} />
        <NumberRow label="Frames per second" value={c.fps} min={2} max={15} onCommit={v => patch({ camera: { fps: v } })} />
        <NumberRow label="Eyes-closed threshold (EAR)" hint="Ignored after calibration" value={c.ear_closed_threshold} min={0.05} max={0.4} step={0.01} onCommit={v => patch({ camera: { ear_closed_threshold: v } })} />
        <NumberRow label="Gentle check-in after (seconds closed)" value={c.closure_seconds} min={0.5} max={10} step={0.5} onCommit={v => patch({ camera: { closure_seconds: v } })} />
        <NumberRow label="Concerned reaction after (closures)" value={c.repeat_count} min={2} max={10} onCommit={v => patch({ camera: { repeat_count: v } })} />
        <NumberRow label="…within (seconds)" value={c.repeat_window_s} min={30} max={900} onCommit={v => patch({ camera: { repeat_window_s: v } })} />
        <NumberRow label="Wake-up prompt after (seconds closed)" value={c.persistent_seconds} min={2} max={60} onCommit={v => patch({ camera: { persistent_seconds: v } })} />
        <ToggleRow label="Bark/meow on the wake-up prompt" checked={c.bark_on_persistent} onChange={v => patch({ camera: { bark_on_persistent: v } })} />
      </Card>
    </>
  )
}

function ModelTab({ s, patch }: P) {
  const { snap } = useApp()
  const m = snap!.model
  const [msg, setMsg] = useState('')
  const [key, setKey] = useState('')
  return (
    <>
      <Card title="Local language model (GGUF, llama.cpp)">
        <div className="row"><label>Status</label><span className="tag" data-testid="model-status">{m.state} · {m.backend}</span></div>
        {m.error && <Banner kind={m.state === 'error' ? 'bad' : 'info'}>{m.error}</Banner>}
        <div className="row"><label>Model file<div className="muted" style={{ wordBreak: 'break-all' }}>{s.model.gguf_path || 'None selected'}</div></label>
          <button className="btn" onClick={async () => { const r = await call<any>('browse_model'); setMsg(r.ok || r.error === 'cancelled' ? '' : r.error) }}>Choose .gguf…</button></div>
        {msg && <Banner kind="bad">{msg}</Banner>}
        <div className="row"><button className="btn" onClick={() => call('reload_model')}>Reload</button><button className="btn" onClick={() => call('unload_model')}>Unload</button></div>
        <p className="muted">MoiPet never downloads models for you. For an Intel i5-1335U with 16 GB RAM, start with a 0.5B–1.5B model at Q4_K_M (≈0.4–1 GB), e.g. Qwen2.5-0.5B/1.5B-Instruct or Llama-3.2-1B-Instruct GGUF. See docs/DEVELOPMENT.md.</p>
      </Card>
      <Card title="Inference">
        <NumberRow label="Context length" value={s.model.n_ctx} min={256} max={16384} step={256} onCommit={v => patch({ model: { n_ctx: v } })} />
        <NumberRow label="CPU threads" hint="Leave 2+ cores free for the UI and camera" value={s.model.n_threads} min={1} max={32} onCommit={v => patch({ model: { n_threads: v } })} />
        <NumberRow label="GPU layers" hint="0 = CPU only (recommended on Iris Xe)" value={s.model.n_gpu_layers} min={0} max={200} onCommit={v => patch({ model: { n_gpu_layers: v } })} />
        <NumberRow label="Max reply tokens" value={s.model.max_tokens} min={16} max={1024} onCommit={v => patch({ model: { max_tokens: v } })} />
        <SliderRow label="Temperature" value={s.model.temperature} min={0} max={2} step={0.05} onChange={v => patch({ model: { temperature: v } })} />
      </Card>
      <Card title="Optional cloud chat (off by default)">
        <Banner kind="warn">If enabled, only your chat messages are sent to the OpenAI API. Camera frames, activity data and files are never sent.</Banner>
        <ToggleRow label="Use cloud model instead of local" checked={s.model.cloud_enabled} onChange={v => patch({ model: { cloud_enabled: v } })} />
        <div className="row"><label htmlFor="apikey">API key {m.cloud_key_set && <span className="tag">stored</span>}</label>
          <input id="apikey" type="password" autoComplete="off" value={key} placeholder="sk-…" onChange={e => setKey(e.target.value)} />
          <button className="btn small" onClick={async () => { const r = await call<any>('set_cloud_key', key); setKey(''); setMsg(r.ok ? '' : 'Could not use the Windows credential store.'); call('get_state').then(st => useApp.setState({ snap: st })) }}>Save</button></div>
        <p className="muted">The key is kept in the Windows Credential Manager, never in settings.json.</p>
      </Card>
    </>
  )
}

function SoundTab({ s, patch }: P) {
  const { snap } = useApp()
  return (
    <>
      <Card title="Volume">
        <ToggleRow label="Mute everything" checked={s.sound.muted} onChange={v => patch({ sound: { muted: v } })} />
        <SliderRow label="Master volume" value={s.sound.master_volume} onChange={v => patch({ sound: { master_volume: v } })} fmt={v => `${Math.round(v * 100)}%`} />
        <ToggleRow label="Allow sounds during focus sessions" checked={s.sound.focus_sounds} onChange={v => patch({ sound: { focus_sounds: v } })} />
      </Card>
      <Card title="Sound categories">
        {snap!.sounds.map(c => (
          <div className="row" key={c}><label>{c}</label><button className="btn small" onClick={() => call('play_test_sound', c)}>Play</button>
            <Toggle checked={s.sound.category_enabled[c] ?? true} label={`${c} sounds`} onChange={v => patch({ sound: { category_enabled: { ...s.sound.category_enabled, [c]: v } } })} /></div>
        ))}
        <p className="muted">Built-in effects are synthesised stand-ins, not recordings. A character pack can provide its own audio.</p>
      </Card>
      <Card title="Voice (text to speech)">
        <ToggleRow label="Speak replies and reminders" checked={s.sound.speak_responses} onChange={v => patch({ sound: { speak_responses: v } })} />
        <SelectRow label="Engine" value={s.sound.tts_engine} options={['auto', 'piper', 'system']} onChange={v => patch({ sound: { tts_engine: v } })} />
        <div className="row"><label>Piper voice (.onnx)<div className="muted" style={{ wordBreak: 'break-all' }}>{s.sound.piper_voice_path || 'None – the Windows system voice is used'}</div></label><button className="btn" onClick={() => call('browse_voice')}>Choose…</button></div>
        <div className="row"><button className="btn" onClick={() => call('speak_test')}>Test voice</button><button className="btn" onClick={() => call('stop_speech')}>Stop</button></div>
      </Card>
    </>
  )
}

function BehaviourTab({ s, patch }: P) {
  const b = s.behaviour
  return (
    <>
      <Card title="Inactivity">
        <ToggleRow label="React when I've been inactive" hint="Only measures time since last keyboard/mouse input. It never records what you type and never assumes you're asleep." checked={b.idle_alert_enabled} onChange={v => patch({ behaviour: { idle_alert_enabled: v } })} />
        <NumberRow label="Inactivity threshold (minutes)" value={b.idle_threshold_min} min={0.1} max={240} step={0.5} onCommit={v => patch({ behaviour: { idle_threshold_min: v } })} />
        <ToggleRow label="Gentle bark/meow" checked={b.idle_bark} onChange={v => patch({ behaviour: { idle_bark: v } })} />
      </Card>
      <Card title="Reminders">
        <NumberRow label="Water reminder every (minutes, 0 = off)" value={b.water_frequency_min} min={0} max={1440} onCommit={v => patch({ behaviour: { water_frequency_min: v } })} />
        <ToggleRow label="Periodic check-ins" checked={b.check_ins} onChange={v => patch({ behaviour: { check_ins: v } })} />
        <NumberRow label="Check-in every (minutes)" value={b.visit_frequency_min} min={0} max={1440} onCommit={v => patch({ behaviour: { visit_frequency_min: v } })} />
      </Card>
      <Card title="Quiet hours">
        <ToggleRow label="Pause reminders during quiet hours" checked={s.pet.quiet_hours.enabled} onChange={v => patch({ pet: { quiet_hours: { enabled: v } } })} />
        <TimeRow label="From" value={s.pet.quiet_hours.start} onChange={v => patch({ pet: { quiet_hours: { start: v } } })} />
        <TimeRow label="Until" value={s.pet.quiet_hours.end} onChange={v => patch({ pet: { quiet_hours: { end: v } } })} />
      </Card>
      <Card title="Screen cleaning">
        <ToggleRow label="Enable cleaning effects" checked={b.cleaning_effects} onChange={v => patch({ behaviour: { cleaning_effects: v } })} />
        <div className="row"><button className="btn" onClick={() => call('cleaning_start', 'overlay')}>Dust sweep only</button><button className="btn" onClick={() => call('cleaning_start', 'character')}>Pet walks &amp; wipes</button><button className="btn primary" onClick={() => call('cleaning_start', 'both')}>Both</button></div>
        <p className="muted">The effect is a transparent animation. It never captures your screen, never blocks clicks, and leaves nothing behind.</p>
      </Card>
    </>
  )
}

function GeneralTab({ s, patch }: P) {
  return (
    <Card title="Pet window">
      <ToggleRow label="Show pet" checked={s.pet.enabled} onChange={v => patch({ pet: { enabled: v } })} />
      <ToggleRow label="Always on top" checked={s.pet.always_on_top} onChange={v => patch({ pet: { always_on_top: v } })} />
      <ToggleRow label="Launch when I sign in to Windows" checked={s.pet.launch_on_start} onChange={v => patch({ pet: { launch_on_start: v } })} />
      <ToggleRow label="Wander around the desktop sometimes" checked={s.pet.wander} onChange={v => patch({ pet: { wander: v } })} />
      <NumberRow label="Pet size (px)" value={s.pet.pet_size} min={60} max={600} onCommit={v => patch({ pet: { pet_size: v } })} />
      <SliderRow label="Animation speed" value={s.pet.animation_speed} min={0.25} max={3} step={0.05} onChange={v => patch({ pet: { animation_speed: v } })} fmt={v => `${v.toFixed(2)}×`} />
    </Card>
  )
}

function PrivacyTab() {
  const [mem, setMem] = useState<{ id: number; text: string }[]>([])
  const load = () => call<{ id: number; text: string }[]>('list_memories').then(setMem).catch(() => {})
  useEffect(() => { load() }, [])
  return (
    <>
      <Card title="What MoiPet does with your data">
        <ul className="muted" style={{ lineHeight: 1.7, paddingLeft: 18 }}>
          <li>Chat history, focus sessions and settings are stored locally in <code>%APPDATA%\MoiPet</code>.</li>
          <li>The camera is off by default. When on, frames are analysed in memory on this PC and discarded – never saved, recorded or uploaded.</li>
          <li>Inactivity detection reads only "seconds since last input" from Windows. Key contents are never captured.</li>
          <li>Screen cleaning is a transparent animation; no screenshots are taken.</li>
          <li>No cloud calls happen unless you enable the optional cloud chat or press "Download face model".</li>
        </ul>
      </Card>
      <Card title="Remembered facts">
        <p className="muted">Say “remember that …” in chat. MoiPet asks before saving anything.</p>
        {mem.length === 0 && <p className="muted">Nothing remembered.</p>}
        {mem.map(m => <div className="row" key={m.id}><label>{m.text}</label><button className="btn small danger" onClick={() => call('delete_memory', m.id).then(load)}>Forget</button></div>)}
      </Card>
    </>
  )
}
