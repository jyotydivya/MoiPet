import { create } from 'zustand'
import { call, onEvent } from '../bridge/bridge'
import { PetStatePayload } from '../bridge/schema'
import type { AppSnapshot, CharacterManifest, ChatMsg, FocusState } from '../bridge/types'

export interface Bubble { id: number; text: string }
interface AppStore {
  ready: boolean
  snap: AppSnapshot | null
  character: CharacterManifest | null
  petState: string
  animation: string | undefined
  bubble: Bubble | null
  facing: 'left' | 'right'
  motion: 'none' | 'walk' | 'run'
  cleaning: { active: boolean; mode: string; seconds: number }
  notice: string
  camMetrics: { status: string; ear: number | null; closed_for: number; confidence: number; closures: number; threshold: number } | null
  chat: { messages: ChatMsg[]; streaming: string; generating: boolean; error: string; pendingMemory: string | null }
  init(): Promise<void>
  setCharacter(id: string): Promise<void>
  patchSettings(patch: Record<string, unknown>): Promise<{ ok: boolean; error?: string }>
  send(text: string): Promise<void>
  dismissBubble(): void
}

let bubbleId = 0
let lastMove = 0, speedEma = 0, motionTimer: ReturnType<typeof setTimeout> | undefined
/** Window movement (wander / approach / cleaning walk) drives locomotion: slow = walk, fast = run, stops 300 ms after the last step. */
function noteMotion(dx: number, set: (p: Partial<AppStore>) => void) {
  const now = performance.now(), dt = Math.max(1, now - lastMove); lastMove = now
  speedEma = speedEma * 0.8 + (Math.abs(dx) / dt * 1000) * 0.2
  set({ motion: speedEma > 450 ? 'run' : 'walk' })
  clearTimeout(motionTimer); motionTimer = setTimeout(() => { speedEma = 0; set({ motion: 'none' }) }, 300)
}
let unsub: (() => void) | null = null

export const useApp = create<AppStore>((set, get) => ({
  ready: false, snap: null, character: null, petState: 'idle', animation: undefined, bubble: null, facing: 'right', motion: 'none',
  cleaning: { active: false, mode: '', seconds: 0 }, notice: '', camMetrics: null,
  chat: { messages: [], streaming: '', generating: false, error: '', pendingMemory: null },

  async init() {
    if (get().ready) return
    unsub?.()
    unsub = onEvent(e => {
      const p = e.payload as any
      switch (e.type) {
        case 'PET_STATE_CHANGED': {
          const r = PetStatePayload.safeParse(p)
          if (r.success) set({ petState: r.data.state, animation: r.data.animation })
          break
        }
        case 'PET_SAY': set({ bubble: { id: ++bubbleId, text: String(p.text ?? '') } }); break
        case 'PET_MOVE': if (typeof p.dx === 'number' && Math.abs(p.dx) > 0.5) { set({ facing: p.dx > 0 ? 'right' : 'left' }); noteMotion(p.dx, set) } break
        case 'CHARACTER_CHANGED': set(s => ({ character: p.character as CharacterManifest, snap: s.snap && { ...s.snap, pet: { ...s.snap.pet, character_id: p.character_id } } })); break
        case 'SETTINGS_CHANGED': set(s => ({ snap: s.snap && { ...s.snap, settings: p.settings } })); break
        case 'LIBRARY_CHANGED': set(s => ({ snap: s.snap && { ...s.snap, characters: p.characters } })); break
        case 'FOCUS_UPDATE': set(s => ({ snap: s.snap && { ...s.snap, focus: p as unknown as FocusState } })); break
        case 'SLEEP_UPDATE': set(s => ({ snap: s.snap && { ...s.snap, sleep: p as any } })); break
        case 'CAMERA_STATE': set(s => ({ snap: s.snap && { ...s.snap, camera: { ...s.snap.camera, state: p.state, message: p.message } }, camMetrics: p.state === 'running' ? s.camMetrics : null })); break
        case 'CAMERA_METRICS': set({ camMetrics: p as any }); break
        case 'MODEL_STATE': set(s => ({ snap: s.snap && { ...s.snap, model: { ...s.snap.model, state: p.state, backend: p.backend, error: p.error } } })); break
        case 'CLEANING_START': set({ cleaning: { active: true, mode: String(p.mode), seconds: Number(p.seconds) } }); break
        case 'CLEANING_STOP': set({ cleaning: { active: false, mode: '', seconds: 0 } }); break
        case 'NOTIFICATION':
          if (p.kind === 'memory_request') set(s => ({ chat: { ...s.chat, pendingMemory: String(p.text) } }))
          else set({ notice: String(p.text ?? '') })
          break
        case 'CHAT_STATE': set(s => ({ chat: { ...s.chat, generating: p.state === 'generating', streaming: p.state === 'generating' ? '' : s.chat.streaming } })); break
        case 'CHAT_TOKEN': set(s => ({ chat: { ...s.chat, streaming: s.chat.streaming + String(p.token ?? '') } })); break
        case 'CHAT_DONE': set(s => ({ chat: { ...s.chat, streaming: '', messages: p.text ? [...s.chat.messages, { role: 'assistant', content: String(p.text) }] : s.chat.messages } })); break
        case 'CHAT_ERROR': set(s => ({ chat: { ...s.chat, error: String(p.message ?? 'Error'), generating: false, streaming: '' } })); break
      }
    })
    const snap = await call<AppSnapshot>('get_state')
    const character = await call<CharacterManifest>('get_character', snap.settings.pet.active_character)
    const history = await call<ChatMsg[]>('chat_history', 50)
    set(s => ({ snap, character, petState: snap.pet.state, ready: true, chat: { ...s.chat, messages: history } }))
  },

  async setCharacter(id) { await call('set_character', id) },   // state arrives via CHARACTER_CHANGED; nothing is reset

  async patchSettings(patch) {
    const r = await call<{ ok: boolean; error?: string }>('update_settings', patch)
    return r
  },

  async send(text) {
    const t = text.trim(); if (!t) return
    set(s => ({ chat: { ...s.chat, error: '', messages: [...s.chat.messages, { role: 'user', content: t }] } }))
    await call('chat_send', t)
  },
  dismissBubble() { set({ bubble: null }) },
}))
