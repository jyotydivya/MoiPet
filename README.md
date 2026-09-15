# Desktop AI Pet

A lightweight, animated desktop companion built with Electron.

## Features
- **Transparent & Frameless:** Lives right on your desktop.
- **Animations:** Idle breathing, blinking, and walking movements.
- **Reminders:** Configurable check-ins and water reminders.
- **Summon Button:** A draggable floating button to call your pet instantly.
- **Chat:** Talk to your pet! Works offline with built-in responses, or you can add an OpenAI API key for smart AI replies.
- **Quiet Mode:** Pause the pet for an hour or set Quiet Hours to avoid interruptions.

## How to Run
1. Double click `run.bat` to launch the application.

## How to Customize Your Pet
1. Open the `assets` folder.
2. Replace `pet.svg` (or modify the code in `src/pet.html` to point to a `.png` or `.gif` image of your choice). Make sure it has a transparent background!
3. The app will automatically scale and animate the new image.

## Reset Position
If the pet or summon button gets lost off-screen (e.g. after changing monitor setups), just run `reset.bat`. This will clear the saved positions and reset them to default.

## AI Mode
To enable the AI:
1. Right-click the system tray icon (or summon button) and open Settings.
2. Check "Enable AI Mode" and paste your OpenAI API Key.
3. Chat with your pet!
