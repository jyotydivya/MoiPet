# Privacy

MoiPet is local-first. This page states exactly what the code does.

## Stored on your PC (`%APPDATA%\MoiPet`)

| Data | Where | Notes |
|---|---|---|
| Settings | `settings.json` | No secrets |
| Chat history, approved memories, focus sessions, live focus/sleep state | `moipet.db` (SQLite) | The chat window's *Clear* button deletes chat; *Settings → Privacy* lists remembered facts with a *Forget* button |
| Imported character packs | `character_packs/` | |
| Log | `moipet.log` (≤ 1.5 MB, rotated) | Errors and lifecycle only; **no chat text, no camera data, no file contents** |
| Optional cloud API key | Windows Credential Manager (`keyring`) | Never in `settings.json` |

## Camera

* **Off by default.** Turning it on shows a permission dialog, and the backend refuses to start the camera unless consent was given (enabling it by editing settings does not bypass this).
* Frames are read with OpenCV, analysed by MediaPipe **in memory**, then discarded. There is no recording, no screenshot, no frame written to disk, and no network call in that path.
* A **“Camera on” chip** is shown next to the pet, the tray icon gets a red dot and the tooltip changes, and the tray menu has a one-click *turn off*.
* The device is released as soon as monitoring stops (also on sleep mode, on errors and on app exit). Failure to open the camera is reported in the UI and cannot crash the app.
* The output is only a drowsiness *estimate* from eye openness. It is not a medical device and not validated sleep detection.

## Activity monitoring

Only “seconds since last keyboard/mouse input” (`GetLastInputInfo`) is read. There are no keyboard hooks and no key contents are ever captured or stored. Idle time never marks you as asleep.

## Screen cleaning

A transparent window draws synthetic dust. It never captures the screen, never intercepts clicks (`WindowTransparentForInput`) and leaves nothing behind.

## Network

MoiPet makes **no network requests** unless you do one of these:

1. press **Download face model** (fetches the 3.7 MB MediaPipe `face_landmarker.task` from `storage.googleapis.com`; no user data is sent);
2. enable **cloud chat** and provide an API key (only the chat messages and the character prompt go to the OpenAI API; never camera frames, activity or files);
3. install models/dependencies yourself (pip/npm/Hugging Face) — outside the app.

## Frontend isolation

The UI is served from a private `moipet://` scheme inside the app; the page cannot read arbitrary files and can only call the allow-listed commands. Character packs are data only and are validated before use.

## Removing your data

Close MoiPet and delete `%APPDATA%\MoiPet`. Remove the API key from Windows Credential Manager (entry `MoiPet`).
