import { act, render, screen, waitFor, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { dispatchEvent } from '../bridge/bridge'
import { mockLog, mockState } from '../bridge/mock'
import { parseEvent } from '../bridge/schema'
import { animationFor, resolveAnimation } from '../animations/adapter'
import { ChatView } from '../chat/ChatView'
import { CharacterView } from '../characters/CharacterView'
import { SettingsView } from '../settings/SettingsView'
import { FocusDashboard } from '../focus/FocusDashboard'
import { useApp } from '../stores/app'
import type { CharacterManifest } from '../bridge/types'

const dog: CharacterManifest = { id: 'default-dog', name: 'Biscuit', description: '', character_type: 'dog', rendering: { type: 'image', image: 'dog.webp', default_size: 180, animation_speed: 1, facing: 'right', camera_distance: 3, model_scale: 1 },
  animations: { idle: { effect: 'breathe' }, happy: { effect: 'bounce' } }, expressions: {}, personality: { system_prompt: '', traits: [], dialogue_style: '' } }
const cat: CharacterManifest = { ...dog, id: 'default-cat', name: 'Mochi', rendering: { ...dog.rendering, type: 'sprite', image: null },
  animations: { idle: { file: 'sprites/idle.png', frames: 4, columns: 4, frame_width: 256, frame_height: 256, fps: 8, loop: true }, celebrate: { file: 'sprites/c.png', frames: 2, columns: 2, frame_width: 256, frame_height: 256, fps: 8 } } }

beforeEach(async () => {
  mockLog.length = 0
  useApp.setState({ ready: false, snap: null, character: null, petState: 'idle', animation: undefined, bubble: null,
    chat: { messages: [], streaming: '', generating: false, error: '', pendingMemory: null } })
  await useApp.getState().init()
})

describe('event schema validation', () => {
  it('accepts well-formed events', () => {
    expect(parseEvent('{"type":"PET_STATE_CHANGED","payload":{"state":"drowsy"}}')?.type).toBe('PET_STATE_CHANGED')
  })
  it('drops unknown types and garbage', () => {
    expect(parseEvent('{"type":"RUN_SHELL","payload":{}}')).toBeNull()
    expect(parseEvent('not json')).toBeNull()
    expect(parseEvent({ payload: {} })).toBeNull()
  })
  it('ignores PET_STATE_CHANGED payloads with a bad priority', () => {
    dispatchEvent({ type: 'PET_STATE_CHANGED', payload: { state: 'hacked', character_id: 'x', priority: 'ultra' } })
    expect(useApp.getState().petState).toBe('idle')
  })
})

describe('animation adapter', () => {
  it('maps behaviour states to animations and falls back gracefully', () => {
    expect(animationFor(cat, undefined, 'celebrating').name).toBe('celebrate')
    expect(animationFor(cat, undefined, 'sleeping').name).toBe('idle')         // cat fixture has no sleep clip
    expect(resolveAnimation(dog, 'celebrate')).toBe('happy')                    // celebrate -> happy fallback
    expect(resolveAnimation(dog, 'nonsense')).toBe('idle')
    expect(resolveAnimation(null, 'idle')).toBe('idle')
  })
})

describe('character rendering and switching', () => {
  it('renders the right renderer per pack type and swaps without remounting the page', () => {
    const { rerender } = render(<CharacterView manifest={dog} size={150} />)
    expect(screen.getByTestId('character')).toHaveAttribute('data-rendering', 'image')
    rerender(<CharacterView manifest={cat} size={150} />)
    expect(screen.getByTestId('character')).toHaveAttribute('data-character', 'default-cat')
    expect(screen.getByTestId('sprite')).toBeInTheDocument()
  })
  it('plays the animation the engine chose', () => {
    render(<CharacterView manifest={cat} animation="celebrate" size={100} />)
    expect(screen.getByTestId('character')).toHaveAttribute('data-animation', 'celebrate')
  })
  it('advances sprite frames over time', async () => {
    vi.useFakeTimers()
    render(<CharacterView manifest={cat} animation="idle" size={100} />)
    expect(screen.getByTestId('sprite')).toHaveAttribute('data-frame', '0')
    await act(async () => { vi.advanceTimersByTime(300) })
    expect(Number(screen.getByTestId('sprite').getAttribute('data-frame'))).toBeGreaterThan(0)
    vi.useRealTimers()
  })
  it('holds the last frame of a non-looping animation', async () => {
    vi.useFakeTimers()
    const once: CharacterManifest = { ...cat, animations: { idle: { file: 'sprites/idle.png', frames: 4, columns: 4, frame_width: 64, frame_height: 64, fps: 20, loop: false } } }
    render(<CharacterView manifest={once} animation="idle" size={100} />)
    await act(async () => { vi.advanceTimersByTime(2000) })
    expect(screen.getByTestId('sprite')).toHaveAttribute('data-frame', '3')
    vi.useRealTimers()
  })
  it('picks the default animation from the pack state_map', () => {
    const m: CharacterManifest = { ...cat, state_map: { walking: 'run' }, animations: { ...cat.animations, run: cat.animations.idle, walk: cat.animations.idle } }
    expect(animationFor(m, undefined, 'walking').name).toBe('run')
    expect(animationFor({ ...m, state_map: {} }, undefined, 'walking').name).toBe('walk')
  })
  it('falls back from run to walk to idle', () => {
    expect(resolveAnimation(cat, 'run')).toBe('idle')
    expect(resolveAnimation({ animations: { idle: cat.animations.idle, walk: cat.animations.idle } }, 'run')).toBe('walk')
  })
  it('mirrors when the pet faces the other way', () => {
    render(<CharacterView manifest={dog} size={100} facing="left" />)
    expect(screen.getByTestId('character').style.transform).toContain('scaleX(-1)')
  })
  it('store reacts to CHARACTER_CHANGED and keeps chat + settings', async () => {
    useApp.setState(s => ({ chat: { ...s.chat, messages: [{ role: 'user', content: 'kept' }] } }))
    act(() => dispatchEvent({ type: 'CHARACTER_CHANGED', payload: { character_id: 'default-cat', character: cat } }))
    const s = useApp.getState()
    expect(s.character?.id).toBe('default-cat'); expect(s.chat.messages[0].content).toBe('kept'); expect(s.snap?.settings.focus.focus_min).toBe(25)
  })
})

describe('animation events', () => {
  it('PET_STATE_CHANGED updates state + animation; PET_SAY shows a bubble', () => {
    act(() => dispatchEvent({ type: 'PET_STATE_CHANGED', payload: { state: 'drowsy', character_id: 'default-dog', priority: 'high', animation: 'drowsy' } }))
    expect(useApp.getState().petState).toBe('drowsy'); expect(useApp.getState().animation).toBe('drowsy')
    act(() => dispatchEvent({ type: 'PET_SAY', payload: { text: 'Wake up!' } }))
    expect(useApp.getState().bubble?.text).toBe('Wake up!')
  })
  it('PET_MOVE flips facing', () => {
    act(() => dispatchEvent({ type: 'PET_MOVE', payload: { dx: -12 } })); expect(useApp.getState().facing).toBe('left')
    act(() => dispatchEvent({ type: 'PET_MOVE', payload: { dx: 8 } })); expect(useApp.getState().facing).toBe('right')
  })
})

describe('chat', () => {
  it('sends, streams tokens and shows the final reply', async () => {
    render(<ChatView />)
    await userEvent.type(screen.getByLabelText('Message'), 'hello{enter}')
    expect(screen.getByText('hello')).toBeInTheDocument()
    expect(mockLog.find(c => c.name === 'chat_send')?.args).toEqual(['hello'])
    await waitFor(() => expect(screen.getByText('Woof! Nice to see you.')).toBeInTheDocument())
    await waitFor(() => expect(screen.getByRole('button', { name: 'Send' })).toBeInTheDocument())   // generation fully finished (no stray events leak into later tests)
  })
  it('shows a stop button while generating and calls chat_cancel', async () => {
    render(<ChatView />)
    act(() => dispatchEvent({ type: 'CHAT_STATE', payload: { state: 'generating' } }))
    await userEvent.click(screen.getByRole('button', { name: 'Stop' }))
    await waitFor(() => expect(mockLog.some(c => c.name === 'chat_cancel')).toBe(true))
  })
  it('explains the no-model state and surfaces errors', () => {
    render(<ChatView />)
    expect(screen.getByTestId('model-state')).toHaveTextContent(/simple replies/i)
    act(() => dispatchEvent({ type: 'CHAT_ERROR', payload: { message: 'boom' } }))
    expect(screen.getByText('boom')).toBeInTheDocument()
  })
  it('asks before remembering', async () => {
    render(<ChatView />)
    act(() => dispatchEvent({ type: 'NOTIFICATION', payload: { kind: 'memory_request', text: 'likes tea' } }))
    await userEvent.click(screen.getByRole('button', { name: 'Yes, remember' }))
    await waitFor(() => expect(mockLog.find(c => c.name === 'confirm_memory')?.args).toEqual([true]))
  })
  it('does not send empty messages', async () => {
    render(<ChatView />); expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
  })
})

describe('settings', () => {
  it('lists characters and switches through the bridge', async () => {
    render(<SettingsView />)
    await userEvent.click(screen.getAllByRole('button', { name: 'Switch to' })[0])
    await waitFor(() => expect(mockLog.find(c => c.name === 'set_character')?.args).toEqual(['default-cat']))
  })
  it('toggling a setting sends a partial patch', async () => {
    render(<SettingsView initialTab="General" />)
    await userEvent.click(screen.getByRole('switch', { name: 'Always on top' }))
    await waitFor(() => expect(mockLog.find(c => c.name === 'update_settings')?.args[0]).toEqual({ pet: { always_on_top: false } }))
  })
  it('number fields commit clamped values on blur', async () => {
    mockLog.length = 0
    render(<SettingsView initialTab="Focus" />)
    const input = screen.getByLabelText('Focus (minutes)')
    fireEvent.change(input, { target: { value: '9999' } }); fireEvent.blur(input)
    await waitFor(() => expect(mockLog.filter(c => c.name === 'update_settings').pop()?.args[0]).toEqual({ focus: { focus_min: 240 } }))
  })
  it('camera is off by default and asks for permission before enabling', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    render(<SettingsView initialTab="Camera" />)
    const sw = screen.getByRole('switch', { name: 'Enable camera monitoring' })
    expect(sw).toHaveAttribute('aria-checked', 'false')
    expect(screen.getByText(/not a medical/i)).toBeInTheDocument()
    await userEvent.click(sw)
    expect(confirm).toHaveBeenCalled(); expect(mockLog.some(c => c.name === 'camera_enable')).toBe(false)      // declined -> nothing sent
    confirm.mockReturnValue(true); await userEvent.click(sw)
    await waitFor(() => expect(mockLog.find(c => c.name === 'camera_enable')?.args).toEqual([true, true]))
  })
  it('model tab tells the user where models come from and never auto-downloads', () => {
    render(<SettingsView initialTab="Chat model" />)
    expect(screen.getByText(/never downloads models/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Choose .gguf…' })).toBeInTheDocument()
  })
})

describe('focus dashboard', () => {
  it('shows ready state, starts a session, renders live remaining time', async () => {
    render(<FocusDashboard />)
    expect(screen.getByTestId('focus-time')).toHaveTextContent('--:--')
    await userEvent.click(screen.getByRole('button', { name: 'Start focus' }))
    await waitFor(() => expect(mockLog.some(c => c.name === 'focus_start')).toBe(true))
    act(() => dispatchEvent({ type: 'FOCUS_UPDATE', payload: { phase: 'focus', running: true, remaining_s: 754, planned_s: 1500, completed_in_cycle: 0, stats: { completed_total: 3, minutes_total: 75, completed_today: 1, minutes_today: 25 }, note: 'Resumed your session after restart.' } }))
    expect(screen.getByTestId('focus-time')).toHaveTextContent('12:34')
    expect(screen.getByText('Resumed your session after restart.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument()
  })
})
