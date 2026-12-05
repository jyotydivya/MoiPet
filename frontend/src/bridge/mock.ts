// Browser-only mock of the Python allow-list so the UI can be developed with `npm run dev` and unit tested.
import { dispatchEvent } from './bridge'
import type { AppSnapshot } from './types'

const chars = [
  { id: 'default-dog', name: 'Biscuit (Dog)', description: 'Mock dog', character_type: 'dog', author: '', license: '', version: '1', builtin: true, rendering: 'sprite', animations: ['idle', 'walk'], expressions: [], sounds: [] },
  { id: 'default-cat', name: 'Mochi (Cat)', description: 'Mock cat', character_type: 'cat', author: '', license: '', version: '1', builtin: true, rendering: 'sprite', animations: ['idle', 'walk'], expressions: [], sounds: [] },
]
export const mockState: AppSnapshot = {
  settings: {
    pet: { enabled: true, pet_size: 220, always_on_top: true, launch_on_start: false, animation_speed: 1, active_character: 'default-dog', wander: true, quiet_hours: { enabled: false, start: '22:00', end: '08:00' } },
    behaviour: { visit_frequency_min: 0, water_frequency_min: 60, check_ins: false, idle_alert_enabled: true, idle_threshold_min: 10, idle_bark: true, notification_cooldown_min: 5, cleaning_effects: true },
    sound: { muted: false, master_volume: 0.7, category_enabled: { bark: true, meow: true }, speak_responses: false, tts_engine: 'auto', piper_voice_path: '', focus_sounds: false },
    focus: { focus_min: 25, break_min: 5, long_break_min: 15, sessions_before_long_break: 4, auto_start_next: false, idle_nudge_in_focus: true },
    sleep: { wake_time: '07:00', alarm_sound: 'alert', alarm_volume: 0.8, bark_enabled: true, snooze_min: 5, escalate: true, camera_during_sleep: false },
    camera: { enabled: false, consent_given: false, device_index: 0, fps: 8, ear_closed_threshold: 0.19, ear_open_baseline: null, closure_seconds: 1.5, repeat_window_s: 120, repeat_count: 3, persistent_seconds: 6, bark_on_persistent: true, face_model_path: '' },
    model: { gguf_path: '', n_ctx: 2048, n_threads: 4, n_gpu_layers: 0, max_tokens: 160, temperature: 0.7, chat_format: '', cloud_enabled: false, cloud_model: 'gpt-4o-mini' },
  },
  characters: chars as any, character_errors: {}, pet: { state: 'idle', priority: 'low', character_id: 'default-dog' },
  focus: { phase: 'idle', running: false, remaining_s: 0, planned_s: 0, completed_in_cycle: 0, stats: { completed_total: 0, minutes_total: 0, completed_today: 0, minutes_today: 0 }, note: '' },
  sleep: { state: 'awake', wake_ts: 0, level: 0, seconds_to_wake: 0 }, camera: { state: 'stopped', message: '', face_model: false, calibrated: false },
  model: { state: 'no_model', backend: 'rules', error: '', path: '', cloud_key_set: false }, quiet_now: false, sounds: ['bark', 'meow', 'alert'],
}

export const mockLog: { name: string; args: unknown[] }[] = []

export async function mockCall(name: string, args: unknown[]): Promise<unknown> {
  mockLog.push({ name, args })
  switch (name) {
    case 'get_state': return structuredClone(mockState)
    case 'update_settings': {
      const patch = args[0] as Record<string, any>
      for (const k of Object.keys(patch)) Object.assign((mockState.settings as any)[k], patch[k])
      dispatchEvent({ type: 'SETTINGS_CHANGED', payload: { settings: structuredClone(mockState.settings) } })
      return { ok: true }
    }
    case 'set_character': {
      mockState.settings.pet.active_character = args[0] as string
      dispatchEvent({ type: 'CHARACTER_CHANGED', payload: { character_id: args[0], character: mockManifest(args[0] as string) } })
      return { ok: true }
    }
    case 'get_character': return mockManifest(args[0] as string)
    case 'chat_history': return []
    case 'chat_send': {
      const words = ['Woof!', ' Nice', ' to', ' see', ' you.']
      dispatchEvent({ type: 'CHAT_STATE', payload: { state: 'generating' } })
      words.forEach((w, i) => setTimeout(() => dispatchEvent({ type: 'CHAT_TOKEN', payload: { token: w } }), 10 * (i + 1)))
      setTimeout(() => { dispatchEvent({ type: 'CHAT_DONE', payload: { text: words.join(''), cancelled: false } }); dispatchEvent({ type: 'CHAT_STATE', payload: { state: 'idle' } }) }, 80)
      return { ok: true }
    }
    default: return { ok: true }
  }
}

function mockManifest(id: string) {
  const cat = id === 'default-cat'
  return { id, name: cat ? 'Mochi' : 'Biscuit', description: '', character_type: cat ? 'cat' : 'dog',
    rendering: { type: cat ? 'sprite' : 'image', default_size: 180, animation_speed: 1, facing: 'right', image: 'dog.webp', camera_distance: 3.2, model_scale: 1 },
    animations: { idle: cat ? { file: 'sprites/idle.png', frames: 8, columns: 8, frame_width: 256, frame_height: 256, fps: 6, loop: true } : { effect: 'breathe', loop: true } },
    expressions: {}, personality: { system_prompt: '', traits: [], dialogue_style: '' } }
}
