import { z } from 'zod'

/** Every message the backend may push. Anything else is dropped (defence in depth against malformed payloads). */
export const EVENT_TYPES = [
  'PET_STATE_CHANGED', 'PET_SAY', 'PET_MOVE', 'PLAY_SOUND', 'CHARACTER_CHANGED', 'SETTINGS_CHANGED', 'CHAT_TOKEN', 'CHAT_DONE', 'CHAT_ERROR',
  'CHAT_STATE', 'FOCUS_UPDATE', 'SLEEP_UPDATE', 'CAMERA_STATE', 'CAMERA_METRICS', 'DROWSINESS_LEVEL', 'ACTIVITY_IDLE', 'CLEANING_START',
  'CLEANING_STOP', 'MODEL_STATE', 'SPEECH_STATE', 'NOTIFICATION', 'LIBRARY_CHANGED',
] as const

export const EventSchema = z.object({
  type: z.enum(EVENT_TYPES),
  payload: z.record(z.string(), z.unknown()).default({}),
  ts: z.number().optional(),
})
export type BackendEvent = z.infer<typeof EventSchema>

export const PetStatePayload = z.object({
  state: z.string(), character_id: z.string(), priority: z.enum(['low', 'normal', 'high', 'critical']),
  event: z.string().optional(), reason: z.string().optional(), animation: z.string().optional(),
  sound: z.string().nullable().optional(), movement: z.string().nullable().optional(),
})
export type PetStatePayload = z.infer<typeof PetStatePayload>

export function parseEvent(raw: unknown): BackendEvent | null {
  try {
    const data = typeof raw === 'string' ? JSON.parse(raw) : raw
    const r = EventSchema.safeParse(data)
    return r.success ? r.data : null
  } catch { return null }
}
