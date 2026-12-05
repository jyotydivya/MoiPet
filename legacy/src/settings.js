// using window.electronAPI from preload

const enabled = document.getElementById('enabled');
const visitFrequency = document.getElementById('visitFrequency');
const waterFrequency = document.getElementById('waterFrequency');
const petSize = document.getElementById('petSize');
const launchOnStart = document.getElementById('launchOnStart');
const aiEnabled = document.getElementById('aiEnabled');
const apiKey = document.getElementById('apiKey');
const quietHoursEnabled = document.getElementById('quietHoursEnabled');
const quietHoursStart = document.getElementById('quietHoursStart');
const quietHoursEnd = document.getElementById('quietHoursEnd');
const saveBtn = document.getElementById('save-btn');

window.electronAPI.invoke('get-config').then(config => {
  enabled.checked = config.enabled;
  visitFrequency.value = config.visitFrequency;
  waterFrequency.value = config.waterFrequency;
  petSize.value = config.petSize;
  launchOnStart.checked = config.launchOnStart;
  aiEnabled.checked = config.aiEnabled;
  apiKey.value = config.apiKey;
  quietHoursEnabled.checked = config.quietHoursEnabled || false;
  quietHoursStart.value = config.quietHoursStart || "22:00";
  quietHoursEnd.value = config.quietHoursEnd || "08:00";
});

saveBtn.addEventListener('click', () => {
  const newConfig = {
    enabled: enabled.checked,
    visitFrequency: parseInt(visitFrequency.value),
    waterFrequency: parseInt(waterFrequency.value),
    petSize: parseInt(petSize.value),
    launchOnStart: launchOnStart.checked,
    aiEnabled: aiEnabled.checked,
    apiKey: apiKey.value.trim(),
    quietHoursEnabled: quietHoursEnabled.checked,
    quietHoursStart: quietHoursStart.value,
    quietHoursEnd: quietHoursEnd.value
  };

  window.electronAPI.send('save-config', newConfig);
  saveBtn.innerText = "Saved!";
  setTimeout(() => saveBtn.innerText = "Save Settings", 2000);
});
