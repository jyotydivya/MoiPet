# MoiPet

A local-first AI desktop companion for Windows: an animated pet that lives on your desktop, chats with a local language model, keeps you focused, notices when you look drowsy, wakes you up, and tidies your screen with a paw.

**Stack:** Python · PySide6 + Qt WebEngine + Qt WebChannel · React 19 + TypeScript + Vite · Three.js / React Three Fiber · Framer Motion · Zustand · llama.cpp (GGUF) · OpenCV + MediaPipe Face Landmarker · Piper TTS (optional) · SQLite · pytest / vitest · PyInstaller.
No Electron, no Node at runtime, no HTTP server.

> MoiPet 1.x was an Electron app. It is preserved in `legacy/` and in git history; `main` is untouched. This is branch `migration/python-qt-react`.

## Features

| | |
|---|---|
| **Desktop pet** | Transparent frameless window, click-through everywhere except the pet, drag anywhere (multi-monitor aware, position remembered), always-on-top option, wandering/approaching, summon, tray icon, launch on startup, hide / pause for an hour |
| **Characters** | Unlimited packs (2D sprite sheets, single-image, 3D GLB). Built in: *Biscuit* (your pixel-art dog, the default), *Frieren* (your chibi pixel-art elf mage; both have idle/blink, walk, run, sit, drowsy, sleep, jump, play, stretch), *Mochi* (cat), *Cubby* (3D demo). Library UI with preview, live switching, import (.zip/folder), removal, validation. Switching keeps your focus session, chat, settings and monitoring |
| **Behaviour engine** | One state machine (idle, walking, playing, happy, sad, sleeping, focus, bored, attention, drowsy, cleaning, celebrating, talking) with priorities, cooldowns, quiet hours and resume-after-interruption; an adapter turns the same event into different reactions per character |
| **Chat** | Local llama.cpp GGUF models (you choose the file), streaming, stop button, persona per character, history in SQLite, “remember that…” memories with confirmation. Falls back to simple built-in replies when no model is set. Optional cloud chat is **off by default** |
| **Drowsiness estimate** | Webcam + MediaPipe eye-openness (EAR) with smoothing, hysteresis, calibration. Blinks are ignored; sustained closure → gentle check-in → concerned reaction → configurable bark/wake-up prompt. **Off by default, explicit consent, visible indicator, nothing recorded** |
| **Activity** | Keyboard/mouse idle time (default 10 min) → pet comes over with a message/sound; never assumes sleep; configurable/disable-able |
| **Sleep & alarm** | Manual sleep mode with wake time, snooze, cancel, alarm sound/volume, progressively louder, optional bark; suppresses reminders and stops the camera |
| **Focus** | Pomodoro (focus / break / long break), pause/resume/stop/skip, history and stats, persists across restarts, quiet during focus, celebration |
| **Audio** | Synthesised bark/meow/footsteps/snore/happy/whine/alert effects (pack-overridable), categories, master volume, mute, focus-quiet, speech queue with Piper or the Windows voice |
| **Screen cleaning** | Transparent dust-and-wipe overlay (click-through, no screenshots) and/or the pet walking across the screen wiping |

## Quick start

```powershell
git checkout migration/python-qt-react
py -3.11 -m venv .venv ; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt            # see docs/DEVELOPMENT.md for the llama-cpp CPU wheel note
cd frontend ; npm install ; npm run build ; cd ..
python -m desktop.app                      # or double-click run.bat
```

### Everyday use (no commands)
Run `create_shortcuts.ps1` once (right-click → Run with PowerShell). It adds one **MoiPet** shortcut, with the pet icon, to the Desktop and Start menu. Click it to open the pet (no console window; builds the frontend on first run if needed); click it again to close it. The tray icon → *Quit MoiPet* also closes it. If the pet ever ends up off-screen after a monitor change, run `reset.bat` to clear its saved position. To start automatically with Windows, turn on *Launch on startup* in Settings.

Detailed setup, model/voice/camera configuration and packaging: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

### Chat model
MoiPet does not download models. Pick any local `.gguf` in *Settings → Chat model*. For an i5-1335U / 16 GB / integrated GPU use a 0.5–1.5 B model at Q4_K_M (e.g. Qwen2.5-0.5B/1.5B-Instruct, Llama-3.2-1B-Instruct). Without one, chat uses simple built-in replies and says so.

### Camera permissions
Camera monitoring is off until you enable it in *Settings → Camera* and accept the permission dialog. You may also need *Windows Settings → Privacy & security → Camera → Let desktop apps access your camera*. Click **Calibrate** once. This is a drowsiness estimate, not a medical or validated sleep detector.

### Creating a character
Drop a `character.json` plus sprite sheets / image / `.glb` into a folder or zip and import it from *Settings → Characters*. Format and validation rules: [docs/CHARACTER_PACKS.md](docs/CHARACTER_PACKS.md). Frieren's art is the project owner's own supplied sheet (`assets/source/frieren_sheet.png`, sliced by `tools/build_frieren_sprites.py`); it is a fan-art character, so do not redistribute the pack without the right to. Other copyrighted characters are not bundled.

## Architecture

```
React (Qt WebEngine, one page per window) ⇄ Qt WebChannel (allow-listed JSON RPC + validated events) ⇄ AppService
                                                                          ├ BehaviourEngine ── CharacterManager / animation adapter
                                                                          ├ ChatService ── llama.cpp | rules | cloud(opt-in)
                                                                          ├ CameraWorker(thread) ── MediaPipe ── DrowsinessDetector
                                                                          ├ FocusEngine · SleepManager · ActivityMonitor (1 Hz tick)
                                                                          ├ Sound policy · SpeechQueue · SQLite · Settings
                                                                          └ Host ⇒ Qt: windows, tray, audio, TTS, dialogs
```
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Privacy
Local by default; camera off by default; no frames stored or sent; no key logging; no network unless you press *Download face model* or enable cloud chat. Details: [docs/PRIVACY.md](docs/PRIVACY.md).

## Verification results (this repo, this machine)

Measured on the development machine (Windows 11, 8 logical cores, 125 % display scaling, Python 3.11.5). **This is not your i5-1335U**; re-run the commands in [docs/TESTING.md](docs/TESTING.md) there.

| Check | Result |
|---|---|
| Python tests (`pytest tests`) | **146 passed**, 0 failed, 0 skipped (includes one test that launches the real app) |
| Frontend tests (`npm test`) / typecheck | **25 passed**, 0 failed / clean |
| Real app run (`--smoke-test`) | React booted over the bridge; dog→cat→3D→dog switched live; chat + settings windows created/destroyed; camera stayed stopped; 0 renderer errors |
| Click-through (Win32 `WindowFromPoint`, DPI-aware) | pet body → pet window ✔; transparent corner → *not* our window ✔ |
| Startup | Python/backend ready ≈ 0.9 s; React pet drawn ≈ 1.35 s after process start (dev run, warm disk cache) |
| Idle RAM (process tree: python + QtWebEngine) | ≈ 330 MB (image pet), ≈ 344 MB (sprite pet), ≈ 366 MB (3D pet) |
| CPU (mean % of one core, pet idle on screen) | ≈ 12 % image, ≈ 9–12 % sprite, ≈ 23–28 % 3D (24 fps render cap); run-to-run noise is several points |
| Animation cadence | page `requestAnimationFrame` ≈ 60 Hz; effects intentionally quantised to ~20 fps, 3D to 24 fps, sprites to their own fps |
| Camera pipeline latency | **1.8 ms mean / 2.4 ms p95** per frame, but on *synthetic no-face* frames (lower bound). Not measured with a real face/webcam |
| LLM latency / tokens per second | **Not measured** – no GGUF model available in the test environment |
| Active-camera RAM/CPU | **Not measured** (no real camera run) |

### Packaging
`pyinstaller moipet.spec --noconfirm --distpath build\dist --workpath build\work` builds a one-folder Windows app (`build\dist\MoiPet\MoiPet.exe`); see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). 
**Packaged build (this machine):** build succeeded; `build\dist\MoiPet\MoiPet.exe` is a ~985 MB folder (Qt WebEngine, MediaPipe, OpenCV, ONNX Runtime and llama.cpp are large). The packaged exe passed the same `--smoke-test` as the dev run (UI boot, live 2D→3D switching, windows created/destroyed, camera stayed off, click-through verified, no renderer errors). Not tested on a clean machine, not code-signed, no installer.

## Known limitations
* Developed on Python 3.11 (3.12+ not run here); Windows only.
* No real-webcam validation and no real-LLM run were possible here (see above); both paths are implemented and tested with mocks/fakes and clearly reported as such. Real-world drowsiness accuracy is unknown and will vary with lighting, glasses and camera position.
* Built-in sound effects are synthesised stand-ins, not recordings; Piper needs a voice you download; Qt/Piper audio output was not listened to.
* Speech *recognition* (listed as optional in the brief) is **not implemented**.
* PyTorch/Transformers are not used by the runtime (llama.cpp + MediaPipe cover the AI needs) and are excluded from the package; ONNX Runtime is present only as Piper's engine.
* 3D: only the generated demo model is tested; facial morph targets and skinned rigs are supported by the renderer but untested with real assets.
* Click-through uses a window mask updated every ≤0.5 s from DOM rectangles; very fast animations that move outside the reported rectangles may briefly be click-through.
* The cat sprites and cube are simple original art. Frieren and the dog are user-supplied artwork; other IP characters are import-only.
* Multi-monitor behaviour is implemented (screen clamp, per-screen overlay) but was tested on a single monitor.

## License
Project code: as in the repository. Built-in cat/cube assets are generated by `tools/generate_packs.py` (MIT). The dog and Frieren sprite sheets are user-supplied artwork (`assets/source/dog_sheet.png`, sliced by `tools/build_dog_sprites.py`; `assets/source/frieren_sheet.png`, sliced by `tools/build_frieren_sprites.py` — Frieren is fan art and should not be redistributed without permission); the previous dog art is kept in `legacy/assets/`.
