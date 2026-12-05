# MoiPet architecture

MoiPet 2.x is a Python/Qt desktop app. Python owns the desktop, the lifecycle, AI, the camera and all behaviour logic. React runs inside Qt WebEngine and only draws what the backend decides.

```
┌──────────────────────────── Python process (PySide6) ───────────────────────────┐
│ desktop/                         backend/ (no Qt imports)                        │
│  app.py  ── QApplication         services/app_service.py   ← composition root    │
│  window_manager.py               │  command allow-list  dispatch(name,args)      │
│   ├ PetWindow (transparent,      core/        config · events · behaviour engine │
│   │   frameless, masked)         intelligence/ llm (llama.cpp) · chat service    │
│   ├ Chat / Settings windows      perception/  camera worker · drowsiness · idle  │
│   └ Cleaning overlay             productivity/ focus (Pomodoro) · sleep/alarm    │
│  system_tray.py                  audio/       synth sounds · policy · speech     │
│  host.py (QtHost: audio, TTS,    characters/  manifest · manager · adapter       │
│           dialogs, autostart)    storage/     SQLite                             │
│  scheme.py  moipet:// handler                                                    │
│  web_channel.py  Bridge ◀──────────── JSON over Qt WebChannel ─────────┐         │
└───────────────────────────────────────────────────────────────────────│─────────┘
                                                                         ▼
                 ┌──────────────── QtWebEngine (one page per window) ───────────────┐
                 │ React 19 + TS · Zustand · Framer Motion · three.js / R3F          │
                 │ views: pet · chat · settings(+library, focus, sleep) · overlay    │
                 └───────────────────────────────────────────────────────────────────┘
```

## Layers and rules

* **backend/** never imports Qt. It talks to the desktop through the small `Host` interface (`backend/services/host.py`: play a sound, move the pet, open a window, pick a file…). Tests use `NullHost`; the app uses `desktop/host.py::QtHost`, which marshals every call onto the GUI thread.
* **Single composition root**: `AppService` builds every subsystem, subscribes to the event bus and exposes `dispatch(name, args)`.
* **One scheduler**: a single 1 Hz `QTimer` calls `AppService.tick()`, which advances focus sessions, the alarm, reminders, idle polling and expiry of timed pet states. All timers are deadline based (wall-clock), so they survive sleep/hibernate and restarts. The frontend owns no timers that decide behaviour.
* **Camera, LLM and TTS each run on their own thread** (`camera-worker`, `llm-generate`/`llm-load`, `piper-synth`). The GUI thread never waits for them; they publish results through the event bus.

## Behaviour engine (`backend/core/behavior.py`)

A table of rules maps *behavioural events* (`USER_RETURNED`, `DROWSY_CHECKIN`, `IDLE_ALERT`, `WAKE_UP`, `FOCUS_COMPLETE`, …) to a target state (`idle, walking, playing, happy, sad, sleeping, focus, bored, attention, drowsy, cleaning, celebrating, talking`), a priority, a hold time and a cooldown.

* Priorities prevent conflicts: a running `high` alert is not interrupted by a `low` one.
* Persistent states (`SLEEP_START`, `FOCUS_START`) become the *resume target*, so a timed interruption (e.g. a drowsy check-in during focus) returns to focus, not to idle.
* Quiet hours, sleep and focus suppress non-essential events; `high`/`critical` events (drowsiness, wake-up) always pass.
* Per-event cooldowns stop repeated nagging.
* Time is injected (`clock`), which is what makes the whole machine unit-testable.

### Animation adapter

The engine decides *what happened*; the character pack decides *how it looks*. `CharacterManager.adapt(character_id, event)` returns `{animation, sound, movement, say}` from the pack's `behaviour_map` (with generic defaults). The same `USER_RETURNED` becomes “runs to you and barks” for the dog and “stretches and meows” for the cat. Missing animations degrade through a fallback chain (`celebrate → happy → idle`), implemented identically in Python and in `frontend/src/animations/adapter.ts`.

## Events and commands

* **Python → React**: `PET_STATE_CHANGED`, `PET_SAY`, `PET_MOVE`, `CHARACTER_CHANGED`, `SETTINGS_CHANGED`, `CHAT_TOKEN/DONE/ERROR/STATE`, `FOCUS_UPDATE`, `SLEEP_UPDATE`, `CAMERA_STATE/METRICS`, `CLEANING_START/STOP`, `MODEL_STATE`, `NOTIFICATION`, … Python rejects unknown types when emitting (`backend/core/events.py`); React validates every incoming message with zod (`frontend/src/bridge/schema.ts`) and drops anything malformed.
* **React → Python**: the only object exposed on the channel is `Bridge.invoke(name, argsJson) -> json`.
  * Names must be in `AppService.build_commands()` (about 45 commands) or in the small per-window set `win.set_regions / win.drag_*`.
  * Arguments are validated per command (types, lengths, pydantic for settings). Payloads over 200 kB are refused.
  * There is **no command that accepts a filesystem path from the page**. Files are chosen in native Qt dialogs that the user operates (`browse_model`, `browse_voice`, `import_character`).
* **No HTTP server.** The page is served through a custom `moipet://app/…` scheme (`desktop/scheme.py`), which also serves character assets after validating them against the pack folder. (`file://` cannot load ES modules; `fetch()` is not allowed on custom schemes in this Qt build, so binary assets use XHR → `blob:` URLs.)

## Windows

* **Pet window**: frameless, `Tool`, translucent, always-on-top optional, page background transparent. The React page reports the rectangles it draws (pet, bubble, buttons) via `win.set_regions`; Python applies them as a window mask. Everything outside is **click-through at the OS level**, and the pet remains clickable/draggable. Verified with real Win32 hit-testing (see TESTING.md).
* **Drag**: pointer events → `win.drag_move(dx,dy)` → `QWidget.move`, clamped to the nearest monitor (`clamp_to_screens`), position saved to settings. Saved positions on unplugged monitors are pulled back on start.
* **Walking**: `QVariantAnimation` moves the window; `PET_MOVE` events tell React which way to face.
* **Chat/Settings**: ordinary framed windows created on demand and destroyed on close.
* **Cleaning overlay**: a full-screen transparent window with `WindowTransparentForInput` (mouse clicks pass through). It draws synthetic dust on a canvas and wipes it; it never reads the screen. In *character* mode the pet window walks a zig-zag path and the overlay wipes where `PET_MOVE` says the pet is.
* **Tray**: summon, chat, focus, sleep, clean, settings, mute, pause 1 h, hide, quit, and a camera-active entry + red dot on the icon.

## Characters

See [CHARACTER_PACKS.md](CHARACTER_PACKS.md). Three renderers (`sprite`, `image`, `model3d`) share one `CharacterView`; switching is a prop change plus a `CHARACTER_CHANGED` event — no restart, no state reset. Focus session, chat history (SQLite), settings and monitoring all live in the backend, so they are untouched.

## AI

`ChatService` builds the prompt from the active character's personality, user-approved memories and the last 10 turns, then streams tokens from a backend: `LlamaCppBackend` (GGUF via llama-cpp-python; CPU by default), `RuleBasedBackend` (offline keyword replies, used when no model is configured or loading failed) or `CloudBackend` (opt-in, key in Windows Credential Manager, only chat text is sent). Cancellation is checked per token. Memory (“remember that…”) is stored only after the user clicks *Yes*.

## Perception

`DrowsinessDetector` is pure logic: EMA smoothing, closed/open **hysteresis**, sustained-closure timing, a repeat window, and an explicit rule that *no face ⇒ reset, never “asleep”*. `Calibrator` takes the median open-eye EAR over four seconds. `CameraWorker` owns capture + MediaPipe Face Landmarker on a dedicated thread, releases the device in a `finally`, and reports `unavailable / error` instead of raising. Idle detection (`GetLastInputInfo`) is separate and never implies sleep.

## Persistence

`%APPDATA%\MoiPet\` — `settings.json` (validated; corrupt files are moved aside), `moipet.db` (messages, memories, focus sessions, kv state for the live focus/sleep session), `character_packs/` (imported packs), `sounds/` (generated effect cache), `moipet.log` (no chat text, no frames).

## Why these choices

| Decision | Reason |
|---|---|
| Window **mask** for click-through | Works without per-event polling; the OS decides hit-testing, so there is no “dead” pet and no CPU cost |
| Custom URL scheme instead of HTTP | No open port, no CORS/loopback attack surface, packs validated in one place |
| CSS keyframes for image effects, sprites on a timer, 24 fps cap for 3D | Measured: framer-motion-driven 60 fps animation of a large transparent image cost ~26 % of a core; quantised CSS costs ~12 % |
| llama.cpp CPU wheels | The target has no CUDA; Iris Xe offload through llama.cpp is not reliably faster |
| Mediapipe tasks (IMAGE mode) at 8 fps | Eye closure is a seconds-scale signal; 8 fps keeps CPU low and leaves cores for the LLM |
