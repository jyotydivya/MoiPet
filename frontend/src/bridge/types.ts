// Shapes mirror backend/services/app_service.py state_snapshot() and backend/characters/manifest.py
export type Rendering = 'sprite' | 'image' | 'model3d'

export interface AnimationDef {
  file?: string; frames?: number; columns?: number; frame_width?: number; frame_height?: number; fps?: number
  effect?: string; clip?: string; loop?: boolean
}
export interface CharacterSummary {
  id: string; name: string; description: string; character_type: string; author: string; license: string; version: string
  builtin: boolean; rendering: Rendering; animations: string[]; expressions: string[]; sounds: string[]
}
export interface CharacterManifest {
  id: string; name: string; description: string; character_type: string; builtin?: boolean
  rendering: { type: Rendering; default_size: number; animation_speed: number; facing: 'left' | 'right'; model?: string | null; image?: string | null; camera_distance: number; model_scale: number; pixel_art?: boolean }
  animations: Record<string, AnimationDef>
  state_map?: Record<string, string>
  expressions: Record<string, { animation?: string | null; morph: Record<string, number> }>
  personality: { system_prompt: string; traits: string[]; dialogue_style: string }
}

export interface Settings {
  pet: { enabled: boolean; pet_size: number; always_on_top: boolean; launch_on_start: boolean; animation_speed: number; active_character: string; wander: boolean
    quiet_hours: { enabled: boolean; start: string; end: string } }
  behaviour: { visit_frequency_min: number; water_frequency_min: number; check_ins: boolean; idle_alert_enabled: boolean; idle_threshold_min: number
    idle_bark: boolean; notification_cooldown_min: number; cleaning_effects: boolean }
  sound: { muted: boolean; master_volume: number; category_enabled: Record<string, boolean>; speak_responses: boolean; tts_engine: string; piper_voice_path: string; focus_sounds: boolean }
  focus: { focus_min: number; break_min: number; long_break_min: number; sessions_before_long_break: number; auto_start_next: boolean; idle_nudge_in_focus: boolean }
  sleep: { wake_time: string; alarm_sound: string; alarm_volume: number; bark_enabled: boolean; snooze_min: number; escalate: boolean; camera_during_sleep: boolean }
  camera: { enabled: boolean; consent_given: boolean; device_index: number; fps: number; ear_closed_threshold: number; ear_open_baseline: number | null
    closure_seconds: number; repeat_window_s: number; repeat_count: number; persistent_seconds: number; bark_on_persistent: boolean; face_model_path: string }
  model: { gguf_path: string; n_ctx: number; n_threads: number; n_gpu_layers: number; max_tokens: number; temperature: number; chat_format: string; cloud_enabled: boolean; cloud_model: string }
}

export interface FocusState { phase: 'idle' | 'focus' | 'break' | 'long_break'; running: boolean; remaining_s: number; planned_s: number; completed_in_cycle: number
  stats: { completed_total: number; minutes_total: number; completed_today: number; minutes_today: number }; note: string }
export interface SleepState { state: 'awake' | 'sleeping' | 'ringing'; wake_ts: number; level: number; seconds_to_wake: number }
export interface CameraState { state: string; message: string; face_model: boolean; calibrated: boolean }
export interface ModelState { state: string; backend: string; error: string; path: string; cloud_key_set: boolean }

export interface AppSnapshot {
  settings: Settings; characters: CharacterSummary[]; character_errors: Record<string, string>
  pet: { state: string; priority: string; character_id: string }
  focus: FocusState; sleep: SleepState; camera: CameraState; model: ModelState; quiet_now: boolean; sounds: string[]
}
export interface ChatMsg { role: 'user' | 'assistant'; content: string; ts?: number }
export interface Result { ok: boolean; error?: string; [k: string]: unknown }
