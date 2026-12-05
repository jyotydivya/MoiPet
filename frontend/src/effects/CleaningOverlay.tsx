import { useEffect, useRef } from 'react'
import { onEvent } from '../bridge/bridge'

interface Speck { x: number; y: number; r: number; a: number; kind: 'dust' | 'smudge'; gone: number }
interface Spark { x: number; y: number; life: number; r: number }

/** Purely synthetic dust drawn on a transparent canvas, wiped by a cloth sweep. No screenshots, no desktop pixels are read. */
export function CleaningOverlay() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const cv = ref.current!, ctx = cv.getContext('2d')!
    let specks: Speck[] = [], sparks: Spark[] = [], running = false, t0 = 0, dur = 12, raf = 0, petPos: { x: number; y: number } | null = null, mode = 'overlay'
    const resize = () => { cv.width = innerWidth; cv.height = innerHeight }
    resize(); addEventListener('resize', resize)

    const start = (m: string, seconds: number) => {
      mode = m; dur = Math.max(4, seconds - 2); t0 = performance.now(); running = true; petPos = null
      const n = Math.round((cv.width * cv.height) / 9000)
      specks = Array.from({ length: n }, () => ({ x: Math.random() * cv.width, y: Math.random() * cv.height, r: 1 + Math.random() * 3, a: 0.25 + Math.random() * 0.4, kind: 'dust', gone: 0 }))
      for (let i = 0; i < 14; i++) specks.push({ x: Math.random() * cv.width, y: Math.random() * cv.height, r: 30 + Math.random() * 60, a: 0.07 + Math.random() * 0.06, kind: 'smudge', gone: 0 })
      cancelAnimationFrame(raf); raf = requestAnimationFrame(frame)
    }
    const stop = () => { running = false }

    const unsub = onEvent(e => {
      const p = e.payload as any
      if (e.type === 'CLEANING_START') start(String(p.mode), Number(p.seconds) || 14)
      else if (e.type === 'CLEANING_STOP') stop()
      else if (e.type === 'PET_MOVE' && p.screen_x != null) petPos = { x: p.screen_x - (p.origin_x ?? 0) + (p.w ?? 0) / 2, y: p.screen_y - (p.origin_y ?? 0) + (p.h ?? 0) * 0.7 }
    })

    const wipeAt = (x: number, y: number, radius: number, now: number) => {
      for (const s of specks) if (!s.gone && Math.hypot(s.x - x, s.y - y) < radius + s.r) { s.gone = now; if (Math.random() < 0.18) sparks.push({ x: s.x, y: s.y, life: 1, r: 6 + Math.random() * 8 }) }
    }
    const frame = (now: number) => {
      ctx.clearRect(0, 0, cv.width, cv.height)
      const prog = (now - t0) / 1000 / dur
      const rows = 5, rowH = cv.height / rows
      let cloth: { x: number; y: number } | null = null
      if (running && mode !== 'character') {                     // autonomous cloth: boustrophedon sweep
        const p = Math.min(0.999, prog) * rows, row = Math.floor(p), f = p - row
        const x = (row % 2 === 0 ? f : 1 - f) * cv.width, y = rowH * (row + 0.5)
        cloth = { x, y }; wipeAt(x, y, rowH * 0.6, now)
      }
      if (running && petPos && (mode === 'character' || mode === 'both')) wipeAt(petPos.x, petPos.y, 70, now)
      if (running && mode === 'character' && !petPos && prog > 0.02) { /* waiting for the pet to walk in */ }
      let alive = 0
      for (const s of specks) {
        const fade = s.gone ? Math.max(0, 1 - (now - s.gone) / 350) : 1
        if (fade <= 0) continue
        alive++
        ctx.globalAlpha = s.a * fade
        ctx.fillStyle = s.kind === 'dust' ? '#7a6f66' : '#a89c92'
        ctx.beginPath(); ctx.arc(s.x, s.y, s.r * (s.gone ? 1 + (1 - fade) : 1), 0, 7); ctx.fill()
      }
      if (cloth) {
        ctx.globalAlpha = 0.85; ctx.fillStyle = '#6aa8ee'; ctx.beginPath(); ctx.roundRect(cloth.x - 36, cloth.y - 26, 72, 52, 14); ctx.fill()
        ctx.strokeStyle = '#3f78c4'; ctx.lineWidth = 3; ctx.stroke()
      }
      for (const sp of sparks) {
        sp.life -= 0.03; if (sp.life <= 0) continue
        ctx.globalAlpha = sp.life; ctx.fillStyle = '#ffe36a'; ctx.beginPath()
        for (let i = 0; i < 8; i++) { const a = (i * Math.PI) / 4, r = i % 2 ? sp.r * 0.35 : sp.r; ctx.lineTo(sp.x + Math.cos(a) * r, sp.y + Math.sin(a) * r) }
        ctx.closePath(); ctx.fill()
      }
      sparks = sparks.filter(s => s.life > 0)
      ctx.globalAlpha = 1
      if (running || alive || sparks.length) raf = requestAnimationFrame(frame)
      else ctx.clearRect(0, 0, cv.width, cv.height)
    }
    return () => { unsub(); removeEventListener('resize', resize); cancelAnimationFrame(raf) }
  }, [])
  return <canvas ref={ref} data-testid="overlay-canvas" style={{ position: 'fixed', inset: 0, pointerEvents: 'none' }} />
}
