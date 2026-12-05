import { useEffect, useState } from 'react'
import type { AnimationDef } from '../bridge/types'
import { assetUrl } from './assets'

/** Frame-based sprite sheet player (horizontal/grid sheets). Frame advance is timer based, not CSS keyframes, so loop=false works. */
export function SpriteCharacter({ id, anim, size, speed }: { id: string; anim: AnimationDef; size: number; speed: number }) {
  const [frame, setFrame] = useState(0)
  const frames = anim.frames ?? 1
  const fps = (anim.fps ?? 8) * speed
  useEffect(() => {
    setFrame(0)
    if (frames <= 1) return
    const loop = anim.loop !== false
    const t = setInterval(() => setFrame(f => (f + 1 >= frames ? (loop ? 0 : f) : f + 1)), 1000 / fps)
    return () => clearInterval(t)
  }, [anim.file, frames, fps, anim.loop])

  const cols = anim.columns ?? frames
  const rows = Math.ceil(frames / cols)
  const fw = anim.frame_width ?? 256, fh = anim.frame_height ?? 256
  const scale = size / Math.max(fw, fh)
  const col = frame % cols, row = Math.floor(frame / cols)
  return (
    <div data-testid="sprite" data-frame={frame} style={{
      width: fw * scale, height: fh * scale, backgroundImage: `url(${assetUrl(id, anim.file ?? '')})`, backgroundRepeat: 'no-repeat',
      backgroundSize: `${cols * fw * scale}px ${rows * fh * scale}px`, backgroundPosition: `${-col * fw * scale}px ${-row * fh * scale}px`,
      imageRendering: 'auto', margin: '0 auto', filter: 'drop-shadow(0 4px 6px rgba(60,40,70,.2))',
    }} />
  )
}
