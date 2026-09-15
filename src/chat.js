// using window.electronAPI from preload

const messagesDiv = document.getElementById('messages');
const input = document.getElementById('chat-input');
const sendBtn = document.getElementById('send-btn');
const closeBtn = document.getElementById('close-btn');

function appendMessage(text, sender) {
  const div = document.createElement('div');
  div.classList.add('msg', sender);
  div.innerText = text;
  messagesDiv.appendChild(div);
  messagesDiv.scrollTop = messagesDiv.scrollHeight;
}

async function sendMessage() {
  const text = input.value.trim();
  if (!text) return;

  appendMessage(text, 'user');
  input.value = '';
  
  // Show typing indicator or just wait
  try {
    const response = await window.electronAPI.invoke('send-message', text);
    appendMessage(response, 'pet');
  } catch (error) {
    appendMessage("Sorry, I couldn't respond right now.", 'pet');
  }
}

input.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') sendMessage();
});

sendBtn.addEventListener('click', sendMessage);
input.addEventListener('keypress', (e) => {
  if (e.key === 'Enter') sendMessage();
});

closeBtn.addEventListener('click', () => {
  window.electronAPI.send('close-chat');
});

// Initial greeting
appendMessage("Hi! I'm listening.", "pet");
