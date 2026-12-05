import { useEffect, useRef, useState } from 'react'
import type { AnimationDef } from '../bridge/types'
import { assetUrl } from './assets'

interface Props { id: string; anim: AnimationDef; size: number; speed: number; pixelArt?: boolean }

const preloaded = new Map<string, Promise<void>>()
function preload(url: string): Promise<void> {
  let p = preloaded.get(url)
  if (!p) {
    p = new Promise<void>(res => { const i = new Image(); i.onload = i.onerror = () => res(); i.src = url })
    preloaded.set(url, p)
  }
  return p
}

/**
 * Sprite-sheet player. Frames come from elapsed time (not a drifting interval), so playback speed is exact and
 * `speed` can change live. A new sheet is preloaded before it replaces the old one (no blank flash between animations).
 * loop=false animations hold their last frame.
 */
export function SpriteCharacter({ id, anim, size, speed, pixelArt }: Props) {
  const [shown, setShown] = useState(anim)
  const [frame, setFrame] = useState(0)
  const startRef = useRef(performance.now())

  // swap to the new animation only once its sheet is decoded (first paint is never delayed; 400 ms safety cap)
  useEffect(() => {
    if (anim.file === shown.file && anim.frames === shown.frames) { if (anim !== shown) setShown(anim); return }
    let alive = true
    const go = () => { if (alive) { startRef.current = performance.now(); setFrame(0); setShown(anim) } }
    const t = setTimeout(go, 400)
    preload(assetUrl(id, anim.file ?? '')).then(() => { clearTimeout(t); go() })
    return () => { alive = false; clearTimeout(t) }
  }, [anim, id])   // eslint-disable-line react-hooks/exhaustive-deps

  const frames = shown.frames ?? 1
  const fps = (shown.fps ?? 8) * speed
  const loop = shown.loop !== false
  useEffect(() => {
    if (frames <= 1) return
    let raf = 0, last = -1
    const tick = (now: number) => {
      const n = Math.floor(((now - startRef.current) / 1000) * fps)
      const f = loop ? n % frames : Math.min(frames - 1, n)
      if (f !== last) { last = f; setFrame(f) }
      if (loop || n < frames - 1) raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [shown, frames, fps, loop])

  const cols = shown.columns ?? frames
  const rows = Math.ceil(frames / cols)
  const fw = shown.frame_width ?? 256, fh = shown.frame_height ?? 256
  const scale = size / Math.max(fw, fh)
  const col = frame % cols, row = Math.floor(frame / cols)
  return (
    <div data-testid="sprite" data-frame={frame} data-anim={shown.file} style={{
      width: Math.round(fw * scale), height: Math.round(fh * scale), backgroundImage: `url(${assetUrl(id, shown.file ?? '')})`, backgroundRepeat: 'no-repeat',
      backgroundSize: `${cols * fw * scale}px ${rows * fh * scale}px`, backgroundPosition: `${-col * fw * scale}px ${-row * fh * scale}px`,
      imageRendering: pixelArt && scale >= 2 ? 'pixelated' : 'auto', margin: '0 auto',
    }} />
  )
}
