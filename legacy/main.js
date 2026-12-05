const { app, BrowserWindow, ipcMain, Tray, Menu, screen, nativeTheme, safeStorage } = require('electron');
const path = require('path');
const fs = require('fs');
const { loadConfig, saveConfig } = require('./config');
const { askAI } = require('./api');

let config = loadConfig();

let petWindow = null;
let summonWindow = null;
let chatWindow = null;
let settingsWindow = null;
let tray = null;
let reminderTimer = null;
let isPaused = false;
let pauseEndTime = 0;

const ASSETS_PATH = path.join(__dirname, 'assets');

// Setup Auto Launch
function updateAutoLaunch() {
  app.setLoginItemSettings({
    openAtLogin: config.launchOnStart
  });
}

function createPetWindow() {
  const { width, height } = screen.getPrimaryDisplay().workAreaSize;
  const size = config.petSize || 150;

  const winWidth = size + 180; // Space for bubble on left
  const winHeight = size + 120; // Space for bubble above

  petWindow = new BrowserWindow({
    width: winWidth,
    height: winHeight,
    x: width - winWidth - 10,
    y: height - winHeight - 10,
    transparent: true,
    frame: false,
    alwaysOnTop: config.alwaysOnTop,
    skipTaskbar: true,
    resizable: false,
    hasShadow: false,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js')
    }
  });

  // Makes window click-through when clicking on transparent parts
  petWindow.setIgnoreMouseEvents(false); // pet handles dragging manually

  petWindow.loadFile('src/pet.html');

  petWindow.webContents.on('did-finish-load', () => {
    petWindow.webContents.send('init-config', config);
    // Trigger startup greeting and animate window across screen
    setTimeout(() => {
      const { width, height } = screen.getPrimaryDisplay().workAreaSize;
      const targetX = width - winWidth - 60;
      const targetY = height - winHeight - 10;

      // Start at left edge
      let currentX = -winWidth;
      petWindow.setPosition(currentX, targetY);
      petWindow.webContents.send('startup');

      const steps = 60;
      let step = 0;
      const interval = setInterval(() => {
        step++;
        currentX += (targetX - currentX) * 0.1; // ease out
        if (currentX >= targetX - 2 || step >= steps) {
          clearInterval(interval);
          petWindow.setPosition(targetX, targetY);
        } else {
          petWindow.setPosition(Math.round(currentX), targetY);
        }
      }, 16); // ~60fps

    }, 500);
  });
}

function createSummonWindow() {
  const size = 50;
  let sx = config.summonPos?.x;
  let sy = config.summonPos?.y;

  if (sx == null || sy == null) {
    const { width } = screen.getPrimaryDisplay().workAreaSize;
    sx = width - size - 10;
    sy = 100;
  }

  summonWindow = new BrowserWindow({
    width: size,
    height: size,
    x: sx,
    y: sy,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js')
    }
  });

  summonWindow.loadFile('src/summon.html');

  summonWindow.on('moved', () => {
    const [x, y] = summonWindow.getPosition();
    config.summonPos = { x, y };
    saveConfig(config);
  });
}

function createChatWindow() {
  if (chatWindow) {
    chatWindow.focus();
    return;
  }

  const [px, py] = petWindow.getPosition();
  const [pw, ph] = petWindow.getSize();

  chatWindow = new BrowserWindow({
    width: 300,
    height: 400,
    x: px - 310, // Left of pet
    y: py - (400 - ph),
    alwaysOnTop: config.alwaysOnTop,
    frame: false,
    transparent: true,
    resizable: false,
    skipTaskbar: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js')
    }
  });

  chatWindow.loadFile('src/chat.html');

  chatWindow.on('closed', () => {
    chatWindow = null;
  });
}

function createSettingsWindow() {
  if (settingsWindow) {
    settingsWindow.focus();
    return;
  }

  settingsWindow = new BrowserWindow({
    width: 400,
    height: 600,
    title: 'Settings',
    autoHideMenuBar: true,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js')
    }
  });

  settingsWindow.loadFile('src/settings.html');

  settingsWindow.on('closed', () => {
    settingsWindow = null;
  });
}

function getTrayIcon() {
  const exts = ['png', 'jpg', 'jpeg', 'gif', 'svg'];
  for (const ext of exts) {
    const p = path.join(ASSETS_PATH, `pet.${ext}`);
    if (fs.existsSync(p)) return p;
    // Check for icon versions just in case
    const p2 = path.join(ASSETS_PATH, `icon.${ext}`);
    if (fs.existsSync(p2)) return p2;
  }
  // Fallback to a blank image to prevent crash
  const { nativeImage } = require('electron');
  return nativeImage.createEmpty();
}

function createTray() {
  try {
    tray = new Tray(getTrayIcon());
    tray.setToolTip('Desktop AI Pet');
  } catch (e) {
    console.error("Failed to create tray icon:", e);
    return;
  }

  const updateContextMenu = () => {
    const contextMenu = Menu.buildFromTemplate([
      { label: 'Summon Pet', click: summonPet },
      { label: 'Chat', click: createChatWindow },
      { label: 'Settings', click: createSettingsWindow },
      { type: 'separator' },
      { label: isPaused ? 'Resume Visits' : 'Pause Pet (1 hour)', click: togglePause },
      { label: 'Quit', click: () => { app.isQuitting = true; app.quit(); } }
    ]);
    tray.setContextMenu(contextMenu);
  };
  updateContextMenu();

  // Make update function globally accessible inside file
  tray.updateMenu = updateContextMenu;
}

function togglePause() {
  isPaused = !isPaused;
  if (isPaused) {
    pauseEndTime = Date.now() + 60 * 60 * 1000; // 1 hour
    if (petWindow) {
      petWindow.webContents.send('force-leave');
    }
  }
  tray.updateMenu();
}

function isQuietHours() {
  if (!config.quietHours?.enabled) return false;
  const now = new Date();
  const current = now.getHours() * 60 + now.getMinutes();

  const [sH, sM] = config.quietHours.start.split(':').map(Number);
  const [eH, eM] = config.quietHours.end.split(':').map(Number);

  const start = sH * 60 + sM;
  const end = eH * 60 + eM;

  if (start < end) {
    return current >= start && current <= end;
  } else {
    // Crosses midnight
    return current >= start || current <= end;
  }
}

function setupReminders() {
  if (reminderTimer) clearInterval(reminderTimer);

  // Check every minute
  reminderTimer = setInterval(() => {
    if (!config.enabled || isQuietHours()) return;

    if (isPaused) {
      if (Date.now() >= pauseEndTime) {
        isPaused = false;
        pauseEndTime = 0;
        tray.updateMenu();
        summonPet(); // Bring pet back
      } else {
        return;
      }
    }

    const minutes = new Date().getMinutes();
    let eventTriggered = false;

    // Water reminder
    if (config.waterFrequency > 0 && minutes % config.waterFrequency === 0) {
      triggerVisit('water');
      eventTriggered = true;
    }

    // Normal check-in (only if water wasn't triggered)
    if (!eventTriggered && config.checkIns && config.visitFrequency > 0 && minutes % config.visitFrequency === 0) {
      triggerVisit('checkin');
    }

  }, 60 * 1000);
}

function triggerVisit(type) {
  if (petWindow) {
    petWindow.webContents.send('visit', type);
  }
}

function summonPet() {
  if (petWindow) {
    petWindow.webContents.send('summon');
  } else {
    createPetWindow();
  }
}

// IPC Events
ipcMain.on('summon', () => {
  summonPet();
});

ipcMain.on('open-chat', () => {
  createChatWindow();
});

ipcMain.on('close-chat', () => {
  if (chatWindow) chatWindow.close();
});

ipcMain.handle('send-message', async (event, msg) => {
  return await askAI(msg, config);
});

ipcMain.handle('get-config', () => {
  return config;
});

ipcMain.on('save-config', (event, newConfig) => {
  config = { ...config, ...newConfig };
  
  const configToSave = { ...config };
  if (configToSave.apiKey && safeStorage.isEncryptionAvailable()) {
    configToSave.apiKey = safeStorage.encryptString(configToSave.apiKey).toString('base64');
  }
  
  saveConfig(configToSave);
  updateAutoLaunch();
  setupReminders();
  if (petWindow) {
    petWindow.webContents.send('update-config', config);
    const size = parseInt(config.petSize);
    petWindow.setSize(size + 180, size + 120);
  }
});

ipcMain.on('drag-window', (event, { x, y, windowType }) => {
  const win = windowType === 'summon' ? summonWindow : petWindow;
  if (win) {
    const [currentX, currentY] = win.getPosition();
    win.setPosition(currentX + x, currentY + y);
  }
});

app.whenReady().then(() => {
  if (config.apiKey && safeStorage.isEncryptionAvailable()) {
    try {
      config.apiKey = safeStorage.decryptString(Buffer.from(config.apiKey, 'base64'));
    } catch (e) {
      // Not encrypted or corrupted
    }
  }

  updateAutoLaunch();
  createPetWindow();
  createSummonWindow();
  createTray();
  setupReminders();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createPetWindow();
    }
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
