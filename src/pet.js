// using window.electronAPI from preload

const petImg = document.getElementById('pet-image');
const bubble = document.getElementById('speech-bubble');
const container = document.getElementById('pet-container');

let config = {};
let speechTimeout = null;

// Initial animation state
petImg.classList.add('anim-idle');

function playSound() {
  if (config && config.sound === false) return;
  try {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (!AudioContext) return;
    const ctx = new AudioContext();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    
    // Play a friendly pop/chime
    osc.type = 'sine';
    osc.frequency.setValueAtTime(600, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(1200, ctx.currentTime + 0.1);
    gain.gain.setValueAtTime(0.1, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.1);
    
    osc.start();
    osc.stop(ctx.currentTime + 0.1);
  } catch(e) {}
}

const extensions = ['png', 'gif', 'webp', 'jpg', 'jpeg', 'svg'];
let extIndex = 0;

function tryLoadImage() {
  if (extIndex >= extensions.length) return; // Exhausted
  const testImg = new Image();
  const src = `../assets/pet.${extensions[extIndex]}`;
  testImg.onload = () => {
    petImg.src = src;
  };
  testImg.onerror = () => {
    extIndex++;
    tryLoadImage();
  };
  testImg.src = src;
}
tryLoadImage();

window.electronAPI.on('init-config', (e, c) => {
  config = c;
  document.documentElement.style.setProperty('--pet-size', (config.petSize || 150) + 'px');
});

window.electronAPI.on('update-config', (e, c) => {
  config = c;
  document.documentElement.style.setProperty('--pet-size', (config.petSize || 150) + 'px');
});

window.electronAPI.on('startup', () => {
  petImg.style.display = 'block';
  petImg.style.transform = 'none';
  petImg.classList.remove('anim-idle');
  petImg.classList.add('anim-walk');
  setTimeout(() => {
    petImg.classList.remove('anim-walk');
    petImg.classList.add('anim-idle');
    playSound();
    showSpeech("Good morning! I'm ready!");
  }, 1000); // Wait for the window slide to finish
});

window.electronAPI.on('summon', () => {
  petImg.style.display = 'block';
  petImg.style.transform = 'none';
  petImg.classList.remove('anim-walk');
  petImg.classList.add('anim-idle');
  playSound();
  showSpeech("I'm here!");
});

window.electronAPI.on('visit', (e, type) => {
  // Play entrance animation
  petImg.classList.remove('anim-idle');
  petImg.classList.add('anim-walk');
  
  setTimeout(() => {
    petImg.classList.remove('anim-walk');
    petImg.classList.add('anim-idle');
    
    let msg = "Hi, checking in.";
    if (type === 'water') {
      msg = "Hi, want some water?";
    } else if (Math.random() > 0.5) {
      msg = "Hi, need a break?";
    } else if (Math.random() > 0.5) {
      msg = "Hi, quick stretch?";
    }

    playSound();
    showSpeech(msg);
  }, 1500); // 1.5s walk in
});

window.electronAPI.on('force-leave', () => {
  showSpeech("Okay, taking a nap!");
  petImg.classList.remove('anim-idle');
  petImg.classList.add('anim-walk');
  petImg.style.transform = `translateX(${window.innerWidth}px)`;
  setTimeout(() => {
    petImg.style.display = 'none';
  }, 1000);
});

function showSpeech(text, duration = 15000) {
  bubble.innerText = text;
  bubble.classList.remove('hidden');

  if (speechTimeout) clearTimeout(speechTimeout);
  
  speechTimeout = setTimeout(() => {
    bubble.classList.add('hidden');
  }, duration);
}

petImg.addEventListener('click', () => {
  if (!isDragging) {
    window.electronAPI.send('open-chat');
  }
});

let isDragging = false;
let startX = 0, startY = 0;

petImg.addEventListener('mousedown', (e) => {
  if (e.button !== 0) return;
  isDragging = false; // Will set to true if moved
  startX = e.clientX;
  startY = e.clientY;
});

window.addEventListener('mousemove', (e) => {
  if (e.buttons !== 1) return;
  const dx = e.clientX - startX;
  const dy = e.clientY - startY;
  if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
    isDragging = true;
    window.electronAPI.send('drag-window', { x: dx, y: dy, windowType: 'pet' });
  }
});

// Implement basic wandering every few minutes occasionally
setInterval(() => {
  if (Math.random() > 0.7) {
    petImg.classList.add('flip');
  } else {
    petImg.classList.remove('flip');
  }
}, 30000);
