const fs = require('fs');
const path = require('path');

const configPath = path.join(__dirname, 'settings.json');

const defaultConfig = {
  enabled: true,
  visitFrequency: 5, // minutes
  waterFrequency: 60, // minutes
  checkIns: true,
  sound: true,
  animationSpeed: 'normal', // slow, normal, fast
  petSize: 150,
  aiEnabled: false,
  apiKey: '',
  launchOnStart: true,
  alwaysOnTop: true,
  quietHours: {
    enabled: false,
    start: '22:00',
    end: '08:00'
  },
  summonPos: { x: null, y: null },
  personality: "You are a tiny desktop companion. You are friendly, slightly playful and concise. You help the user remember to drink water, stretch and take breaks, but you are not annoying or overly enthusiastic. Most responses should be 1-2 sentences. Talk like a small companion sitting on the user's desktop, not like an AI assistant."
};

function loadConfig() {
  if (fs.existsSync(configPath)) {
    try {
      const data = fs.readFileSync(configPath, 'utf8');
      return { ...defaultConfig, ...JSON.parse(data) };
    } catch (e) {
      console.error('Error reading config', e);
      return { ...defaultConfig };
    }
  }
  return { ...defaultConfig };
}

function saveConfig(config) {
  try {
    fs.writeFileSync(configPath, JSON.stringify(config, null, 2));
  } catch (e) {
    console.error('Error writing config', e);
  }
}

module.exports = { loadConfig, saveConfig };
