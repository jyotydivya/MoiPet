import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { call } from '../bridge/bridge'
import { CharacterView } from '../characters/CharacterView'
import { useApp } from '../stores/app'

/** Tells Python which rectangles are interactive; everything else in this transparent window is click-through. */
function useHitRegions(root: React.RefObject<HTMLElement | null>) {
  const last = useRef('')
  const timer = useRef<number | undefined>(undefined)
  const push = useCallback(() => {
    if (timer.current !== undefined) return            // coalesce bursts (animations mutate style every frame)
    timer.current = window.setTimeout(() => { timer.current = undefined; measure() }, 120)
  }, [])
  const measure = useCallback(() => {
    if (!root.current) return
    const rects = [...root.current.querySelectorAll<HTMLElement>('[data-hit]')].map(el => {
      const r = el.getBoundingClientRect(); return [Math.floor(r.left) - 4, Math.floor(r.top) - 4, Math.ceil(r.width) + 8, Math.ceil(r.height) + 8]
    })
    const key = JSON.stringify(rects)
    if (key !== last.current) { last.current = key; call('win.set_regions', rects).catch(() => {}) }
  }, [root])
  useEffect(() => {
    const ro = new ResizeObserver(push); const mo = new MutationObserver(push)
    // style/transform mutations are ignored on purpose: animated children change them every frame
    if (root.current) { ro.observe(root.current); mo.observe(root.current, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'hidden', 'data-hit'] }) }
    const t = setInterval(measure, 500)   // catches layout shifts that produce no DOM mutation
    measure()
    return () => { ro.disconnect(); mo.disconnect(); clearInterval(t); clearTimeout(timer.current) }
  }, [push, measure, root])
}

const actions: [string, string, () => void][] = [
  ['💬', 'Chat', () => call('open_window', 'chat')],
  ['🎯', 'Focus', () => call('open_window', 'focus')],
  ['🌙', 'Sleep', () => call('open_window', 'sleep')],
  ['🧹', 'Clean the screen', () => call('cleaning_start', 'both')],
  ['⚙️', 'Settings', () => call('open_window', 'settings')],
  ['👋', 'Hide', () => call('hide_pet')],
]

export function PetView() {
  const { snap, character, petState, animation: stateAnimation, bubble, facing, motion: locomotion, dismissBubble } = useApp()
  const animation = locomotion !== 'none' && !['sleeping', 'cleaning'].includes(petState) ? locomotion : stateAnimation
  const root = useRef<HTMLDivElement>(null)
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null)
  const [hover, setHover] = useState(false)
  useHitRegions(root)

  useEffect(() => { if (!bubble) return; const t = setTimeout(dismissBubble, 12000); return () => clearTimeout(t) }, [bubble, dismissBubble])

  const size = snap?.settings.pet.pet_size ?? 180
  const speed = snap?.settings.pet.animation_speed ?? 1
  const sleep = snap?.sleep.state
  const camOn = snap?.camera.state === 'running' || snap?.camera.state === 'starting'
  const focus = snap?.focus

  const down = (e: React.PointerEvent) => { if (e.button !== 0) return; (e.target as Element).setPointerCapture?.(e.pointerId); drag.current = { x: e.screenX, y: e.screenY, moved: false }; call('win.drag_begin').catch(() => {}) }
  const move = (e: React.PointerEvent) => {
    const d = drag.current; if (!d) return
    if (!d.moved && Math.abs(e.screenX - d.x) + Math.abs(e.screenY - d.y) < 4) return
    d.moved = true; call('win.drag_move', e.screenX - d.x, e.screenY - d.y).catch(() => {})
  }
  const up = () => { const d = drag.current; drag.current = null; call('win.drag_end').catch(() => {}); if (d && !d.moved) call('open_window', 'chat') }

  return (
    <div ref={root} className="pet-root" onPointerEnter={() => setHover(true)} onPointerLeave={() => setHover(false)}>
      <div className="pet-stage">
        <AnimatePresence>
          {sleep === 'ringing' && (
            <motion.div className="alarm" data-hit initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <button className="btn primary" onClick={() => call('sleep_cancel')}>I'm awake</button>
              <button className="btn" onClick={() => call('sleep_snooze')}>Snooze</button>
            </motion.div>
          )}
          {bubble && (
            <motion.div key={bubble.id} className="bubble" data-hit role="status" onClick={dismissBubble} initial={{ opacity: 0, scale: .85, y: 8 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: .9 }}>
              {bubble.text}
            </motion.div>
          )}
        </AnimatePresence>
        {hover && (
          <motion.div className="pet-actions" data-hit initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
            {actions.map(([icon, label, fn]) => <button key={label} title={label} aria-label={label} onClick={fn}>{icon}</button>)}
          </motion.div>
        )}
        <div className="pet-body" data-hit onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onDoubleClick={() => call('pet_petted')} onContextMenu={e => { e.preventDefault(); call('open_window', 'settings') }}>
          {sleep === 'sleeping' && <span className="zzz">Zzz</span>}
          <CharacterView manifest={character} animation={animation} state={petState} size={size} facing={facing} speed={speed} />
        </div>
        <div style={{ display: 'flex', gap: 6, marginTop: 4 }}>
          {camOn && <span className="chip" data-hit title="Camera monitoring is on. Frames stay on this PC."><span className="cam-dot" /> Camera on</span>}
          {focus && focus.phase !== 'idle' && <span className="chip" data-hit>{focus.phase === 'focus' ? '🎯' : '☕'} {fmt(focus.remaining_s)}{focus.running ? '' : ' (paused)'}</span>}
        </div>
      </div>
    </div>
  )
}

export const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
