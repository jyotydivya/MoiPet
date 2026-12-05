# Legacy Electron version (v1)

The original Electron + JavaScript MoiPet, kept for reference and git history. It is **not** used by MoiPet 2.x (Python + PySide6 + React).

Everything it did has a counterpart in v2: floating transparent pet, drag, summon, chat (offline replies → `RuleBasedBackend`; OpenAI → opt-in `CloudBackend`), water/check-in reminders, quiet hours, pause for an hour (tray), launch on startup, settings. Existing `settings.json` values (visit/water frequency, pet size, always-on-top, quiet hours, launch on start) are migrated once if this folder contains one; API keys are deliberately **not** migrated (re-enter them in Settings → Chat model; they go to Windows Credential Manager).
