# Testing

```powershell
.\.venv\Scripts\python -m pytest tests -q                 # all Python tests incl. the real-app GUI test (~25 s)
.\.venv\Scripts\python -m pytest tests -q -m "not slow"   # skip the GUI/process test
cd frontend; npm test                                     # vitest (component/store tests)
cd frontend; npm run typecheck
.\.venv\Scripts\python -m desktop.app --smoke-test report.json   # boots the real UI and writes a verification report
.\.venv\Scripts\python -m desktop.app --perf perf.json           # startup / RAM / CPU / FPS measurement
.\.venv\Scripts\python tools\measure_camera_pipeline.py          # MediaPipe pipeline latency (synthetic frames)
```

`python -m desktop.app --tour tour.json` drives every dog animation through real behaviour events in the live window (reads `data-anim`/`data-frame` from the DOM, saves screenshots) and checks drag, click-to-chat, always-on-top, walking/facing while moving and click-through.

## What is covered

| Area | Where | What is checked |
|---|---|---|
| Behaviour engine | `tests/test_behavior.py` | every rule reaches its state; priority blocking/interrupting; cooldowns; quiet hours incl. midnight wrap; sleep/focus suppress and *resume* after interruption; character switch re-publishes the same state; event payload shape |
| Config / SQLite / events | `tests/test_config_storage.py` | privacy-safe defaults; validation leaves state unchanged; corrupt file fallback; legacy migration never copies an API key; unknown event rejected; history/memories/focus stats persist across reopen |
| Character packs | `tests/test_characters.py` | built-ins validate; import via folder & zip; 8 malformed-manifest cases; scripts/html/exe refused; zip-slip; failed import leaves library untouched; traversal and `character.json` blocked on the asset resolver; adapter gives different reactions per character; fallback chain |
| Focus / sleep | `tests/test_productivity.py` | completion → break → long break; pause/resume; abandoned sessions; **restart persistence** (running, paused and “finished while closed”); alarm ring → escalation → dismiss; snooze; escalation off |
| Drowsiness / camera / activity | `tests/test_perception.py` | EAR formula; normal blinks never alert; sustained closure → one check-in; repeated; persistent; hysteresis; missing face ≠ sleep; low-confidence ignored; calibration median; camera worker with a **mock** camera: stream, release on stop, open failure, missing model, inference exception, frames stop, double start, thread count after repeated cycles |
| Chat | `tests/test_chat.py` | token streaming, SQLite persistence, per-character personality in the prompt and history preserved across a switch, cancellation, concurrent-send rejection, no-model and missing-GGUF fallbacks, corrupt GGUF rejected by real llama.cpp, memory needs approval, cloud off by default |
| Service integration | `tests/test_service.py` | command allow-list & argument validation; no path-taking commands; JSON channel layer; camera never auto-starts and needs consent; enable/disable releases device; camera failure is survivable; sleep stops camera and mutes reminders; alarm escalation & bark toggle; idle alert/return/disable/sleep interplay; character switch preserves focus+chat+settings; malicious pack rejected; sound policy (mute/category/focus/override); cleaning start/stop/disabled; water reminder & quiet hours |
| Qt layer | `tests/test_desktop.py` | `moipet://` handler serves app/assets and refuses 8 traversal variants; screen clamp; **real app run (see below)** |
| Frontend | `frontend/src/test/app.test.tsx` (25) | zod event validation; animation adapter fallbacks; renderer chosen per pack type and swapped live; sprite frame advance; facing mirror; store reaction to events; chat send/stream/stop/error/memory prompt; settings patching & clamping; camera consent dialog; model tab wording; focus dashboard live update |
| Perf guards | `tests/test_perf.py` | detector per-frame cost, engine throughput, SQLite write latency (generous ceilings) |

### The real-app test (`test_real_app_boots_switches_characters_and_cleans_up`)

Starts `python -m desktop.app` for real (Qt WebEngine, built React bundle, WebChannel) with a temporary data folder, then checks through the DOM and Win32:

* React boots and receives state over the bridge;
* switching to the cat (sprite), the cube (WebGL canvas present) and back happens **without a restart** and persists;
* chat and settings windows are created and then destroyed;
* the camera never started;
* **click-through**: `WindowFromPoint` on the pet resolves to the pet window, and on the window's transparent corner it does not (DPI-aware);
* no renderer errors were logged (`ErrorMessageLevel` console messages).

## Not covered / mocked (read this before trusting a green run)

* **No real webcam was used.** Camera tests use fake sources/estimators; they validate logic and resource handling, **not** accuracy on real faces, lighting, glasses or head poses. `measure_camera_pipeline.py` times MediaPipe on synthetic no-face frames only (a lower bound); `--real` opens your camera for 10 s *only if you run it*.
* **No real LLM inference** ran: no GGUF model exists in this environment. The llama.cpp path is verified for load failures; streaming/cancel/persona/memory use an in-process fake backend. Latency and tokens/s are **unmeasured**.
* **Audio output** (QSoundEffect, Qt TTS, Piper) is wired and exercised for control flow with a recording host, but nobody listened to it; the synthesised effects are untested by ear. Piper was not run with a real voice.
* The click-through and drag behaviour were verified on one Windows 11 machine at 125 % scaling, single monitor. Multi-monitor clamp logic is unit-tested only in the single-monitor case.
* The desktop test only runs on Windows and needs `frontend/dist` (it skips otherwise).
* The PyInstaller build was smoke-launched (see README); it has not been tested on a clean machine.
* Wake alarm, 10-minute idle alert and focus timers are tested with an injected clock, not by waiting in real time.

## Latest results

See the README section “Verification results” (kept next to the commands that produced them).
