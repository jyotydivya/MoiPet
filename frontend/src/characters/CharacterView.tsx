import { lazy, Suspense } from 'react'
import type { CharacterManifest } from '../bridge/types'
import { animationFor, EFFECTS } from '../animations/adapter'
import { assetUrl } from './assets'
import { SpriteCharacter } from './SpriteCharacter'

/** Effects are quantised to ~20 fps: indistinguishable for slow idle motion, and it avoids re-compositing a transparent window at 60 Hz. */
const EFFECT_FPS = 20
const EXPRESSION_FOR_STATE: Record<string, string> = { drowsy: 'sleepy', sleeping: 'sleepy', celebrating: 'happy' }
const ModelCharacter = lazy(() => import('./ModelCharacter'))

export interface CharacterViewProps {
  manifest: CharacterManifest | null
  animation?: string
  state?: string
  size: number
  facing?: 'left' | 'right'
  speed?: number
}

/** Chooses a renderer from the pack's declared rendering type. Behaviour never lives here: it only draws what the engine decided. */
export function CharacterView({ manifest, animation, state, size, facing = 'right', speed = 1 }: CharacterViewProps) {
  if (!manifest) return <div style={{ width: size, height: size }} />
  const { name, def } = animationFor(manifest, animation, state)
  const flip = facing !== manifest.rendering.facing
  const s = speed * manifest.rendering.animation_speed
  const common = { 'data-testid': 'character', 'data-character': manifest.id, 'data-animation': name, 'data-rendering': manifest.rendering.type } as const
  const wrapStyle = { width: size, height: size, transform: flip ? 'scaleX(-1)' : undefined } as const

  if (manifest.rendering.type === 'sprite' && def) {
    // sprite packs size the wrapper to the artwork so the click/drag hit-region hugs the character
    return <div {...common} style={{ ...wrapStyle, width: 'fit-content', height: 'fit-content' }}><SpriteCharacter id={manifest.id} anim={def} size={size} speed={s} pixelArt={manifest.rendering.pixel_art} /></div>
  }
  if (manifest.rendering.type === 'model3d') {
    return <div {...common} style={wrapStyle}><Suspense fallback={null}><ModelCharacter manifest={manifest} expression={EXPRESSION_FOR_STATE[state ?? ''] ?? state} clip={def?.clip ?? 'Idle'} loop={def?.loop ?? true} size={size} speed={s} /></Suspense></div>
  }
  const fx = EFFECTS[def?.effect ?? 'none'] ?? EFFECTS.none
  const src = assetUrl(manifest.id, manifest.rendering.image ?? '')
  return (
    <div {...common} style={{ ...wrapStyle, display: 'flex', alignItems: 'flex-end', justifyContent: 'center', position: 'relative' }}>
      <div aria-hidden style={{ position: 'absolute', bottom: 0, left: '15%', right: '15%', height: size * 0.08, borderRadius: '50%', background: 'radial-gradient(closest-side, rgba(40,30,50,.28), transparent)' }} />
      <img key={name} className={`fx fx-${def?.effect ?? 'none'}`} src={src} alt={manifest.name} draggable={false}
        style={{ maxWidth: '100%', maxHeight: '100%', objectFit: 'contain', transformOrigin: '50% 100%', userSelect: 'none', willChange: 'transform',
          animationDuration: `${fx.duration / s}s`, animationTimingFunction: `steps(${Math.max(2, Math.round((fx.duration / s) * EFFECT_FPS / 2))})`, animationIterationCount: def?.loop === false ? 1 : 'infinite' }} />
    </div>
  )
}
