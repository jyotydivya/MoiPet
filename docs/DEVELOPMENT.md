# Development

## Requirements

* Windows 10/11 x64
* Python **3.11 or newer** (the code uses no 3.12-only features; it was developed and tested on **3.11.5**. 3.12+ is the recommended target but has not been run here.)
* Node 20+ / npm 10+ (development and production *builds* only — the packaged app does not need Node)

## Setup

```powershell
git checkout migration/python-qt-react
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install PySide6 pydantic psutil numpy opencv-python mediapipe onnxruntime keyring pillow pytest pytest-qt pyinstaller
pip install piper-tts                                    # optional neural TTS
pip install llama-cpp-python --only-binary=:all: --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
# requirements.txt lists everything (torch/transformers are optional and unused at runtime)

cd frontend; npm install; npm run build; cd ..            # produces frontend/dist (served through moipet://)
python tools/generate_packs.py                            # only needed if you change the built-in art
```

## Run

```powershell
python -m desktop.app                    # normal start (pet appears bottom-right, tray icon added)
python -m desktop.app --data-dir C:\tmp\moipet-dev      # isolated data folder
set MOIPET_SOFTWARE=1 & python -m desktop.app           # force software rendering if your GPU driver misbehaves
```

Or double-click `run.bat`.

### Frontend dev loop

`npm run dev` serves the React app in a normal browser using the **mock bridge** (`src/bridge/mock.ts`), so UI work does not need Python. Character images will not load there (they come from the Python scheme handler). To see the real thing, rebuild (`npm run build`) and restart the app; the Qt page loads `frontend/dist`.

## Adding a local chat model

MoiPet never downloads language models. For an i5-1335U / 16 GB / no CUDA, use a **0.5 B–1.5 B parameter GGUF at Q4_K_M** (≈ 0.4–1 GB):

* e.g. *Qwen2.5-0.5B-Instruct* or *Qwen2.5-1.5B-Instruct* (`Q4_K_M.gguf`), *Llama-3.2-1B-Instruct* (`Q4_K_M.gguf`) from Hugging Face.
* Save the file anywhere (`models/` in the repo is git-ignored for `*.gguf`).
* *Settings → Chat model → Choose .gguf…* Loading happens on a worker thread; the chat header shows *Loading model… / Local model ready / error*.
* Tuning: threads 4 is a good start (leave cores for UI + camera), context 2048, GPU layers 0. The chat template is read from the GGUF metadata; set `chat_format` in `settings.json` only if a model lacks one.
* If loading fails the chat keeps working with the built-in rule-based replies and shows the reason.

## Camera monitoring

*Settings → Camera*: install the face model once (button, or copy `face_landmarker.task` to `models/` or `%APPDATA%\MoiPet`), enable monitoring (permission dialog), then **Calibrate** while looking at the screen. If Windows blocks the camera: *Settings → Privacy & security → Camera → Let desktop apps access your camera*.

## Voice

Without configuration the Windows system voice (Qt TextToSpeech) is used when *Speak replies* is on. For Piper, download a voice (`*.onnx` + `*.onnx.json`) from the Piper voices repository, then *Settings → Sound → Choose…*. No voice is bundled.

## Packaging (Windows)

```powershell
cd frontend; npm ci; npm run build; cd ..
pyinstaller moipet.spec --noconfirm --distpath build\dist --workpath build\work
build\dist\MoiPet\MoiPet.exe
```

One-folder build, `console=False`, torch/transformers/matplotlib/scipy/tkinter excluded. No models are included (the face model is included if `models/face_landmarker.task` exists at build time). The packaged app still starts through Python/PySide6.

## Project layout

```
desktop/      Qt shell: app, window_manager, system_tray, web_channel, scheme (moipet://), host
backend/      core · intelligence · perception · productivity · audio · characters · storage · services
frontend/     React app (src/bridge, characters, animations, chat, settings, focus, effects, stores)
character_packs/  default_dog · default_cat · default_cube3d · custom/
tools/        generate_packs.py · measure_camera_pipeline.py
tests/        pytest suites (see TESTING.md)
legacy/       the original Electron app (kept for reference; not used)
docs/ assets/ models/
```

## Conventions

* No Qt imports under `backend/`. New OS-facing capability ⇒ add a method to `services/host.py` (+ `NullHost`) and implement it in `desktop/host.py`.
* New frontend→backend call ⇒ add it to `AppService.build_commands()` with validation and a test in `tests/test_service.py`. Never add a command that takes a filesystem path from the page.
* New pet reaction ⇒ add a rule in `core/behavior.py::RULES`, then optional `behaviour_map` entries in packs.
