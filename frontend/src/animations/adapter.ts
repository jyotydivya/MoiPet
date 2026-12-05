import type { AnimationDef, CharacterManifest } from '../bridge/types'

/** Same fallback chains as backend/characters/manager.py so a character that lacks an animation degrades gracefully. */
const FALLBACKS: Record<string, string[]> = {
  run: ['walk', 'idle'], celebrate: ['happy', 'idle'], happy: ['idle'], sad: ['idle'], drowsy: ['sleep', 'idle'], attention: ['happy', 'idle'], talk: ['idle'],
  focus: ['idle'], play: ['happy', 'walk', 'idle'], bored: ['sad', 'idle'], cleaning: ['walk', 'idle'], walk: ['idle'], sleep: ['idle'],
}
export const STATE_TO_ANIM: Record<string, string> = {
  idle: 'idle', walking: 'walk', playing: 'play', happy: 'happy', sad: 'sad', sleeping: 'sleep', focus: 'focus', bored: 'bored',
  attention: 'attention', drowsy: 'drowsy', cleaning: 'cleaning', celebrating: 'celebrate', talking: 'talk',
}

export function resolveAnimation(m: Pick<CharacterManifest, 'animations'> | null, wanted: string | undefined): string {
  if (!m) return 'idle'
  const names = Object.keys(m.animations)
  for (const c of [wanted, ...(FALLBACKS[wanted ?? ''] ?? []), 'idle']) if (c && names.includes(c)) return c
  return names[0] ?? 'idle'
}

export function animationFor(m: CharacterManifest | null, animation: string | undefined, state: string | undefined): { name: string; def: AnimationDef | null } {
  const wanted = animation ?? m?.state_map?.[state ?? 'idle'] ?? STATE_TO_ANIM[state ?? 'idle']
  const name = resolveAnimation(m, wanted)
  return { name, def: m?.animations[name] ?? null }
}

/** Allow-listed effect presets for single-image characters. Implemented as CSS keyframes (styles.css) so they run on the compositor. */
export const EFFECTS: Record<string, { duration: number }> = {
  none: { duration: 1 }, breathe: { duration: 3.2 }, bob: { duration: 0.55 }, sway: { duration: 0.9 }, bounce: { duration: 0.55 }, shake: { duration: 0.6 },
  float: { duration: 2.4 }, sleep: { duration: 3.6 }, droop: { duration: 2.8 }, spin: { duration: 0.9 }, pulse: { duration: 0.4 },
}
