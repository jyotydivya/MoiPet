# PyInstaller spec for MoiPet (Windows, one-folder build).  Build:  pyinstaller moipet.spec --noconfirm
# The React bundle must exist first:  (cd frontend && npm ci && npm run build)
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

root = Path(SPECPATH)
datas = [(str(root / "frontend" / "dist"), "frontend/dist"),
         (str(root / "character_packs"), "character_packs"),
         (str(root / "assets" / "moipet.png"), "assets")]
face = root / "models" / "face_landmarker.task"
if face.exists():
    datas.append((str(face), "models"))
binaries = collect_dynamic_libs("llama_cpp")
datas += collect_data_files("llama_cpp") + collect_data_files("mediapipe") + collect_data_files("piper_tts")
hidden = collect_submodules("backend") + collect_submodules("desktop") + ["PySide6.QtTextToSpeech", "PySide6.QtMultimedia", "winreg"]

a = Analysis([str(root / "desktop" / "app.py")], pathex=[str(root)], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["torch", "torchvision", "transformers", "tensorflow", "matplotlib", "tkinter", "pytest", "IPython", "jax", "jaxlib", "scipy"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MoiPet", console=False, icon=str(root / "assets" / "moipet.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="MoiPet")
