/**
 * HIK — Renderer (GUI State Machine + Waveform Visualizer)
 * Manages 7 orb states, chat history, settings, and WebSocket messages.
 */

// ─── State Machine ───

const STATES = {
  SLEEPING: 'sleeping',
  WAKE_DETECTED: 'wake-detected',
  LISTENING: 'listening',
  PROCESSING: 'processing',
  SPEAKING: 'speaking',
  ERROR: 'error',
  FOLLOW_UP: 'follow-up',
};

const STATE_LABELS = {
  [STATES.SLEEPING]: 'Sleeping',
  [STATES.WAKE_DETECTED]: 'Wake!',
  [STATES.LISTENING]: 'Listening...',
  [STATES.PROCESSING]: 'Thinking...',
  [STATES.SPEAKING]: 'Speaking',
  [STATES.ERROR]: 'Error',
  [STATES.FOLLOW_UP]: 'Anything else?',
};

let currentState = STATES.SLEEPING;
let chatMessages = [];
const MAX_CHAT = 20;
let responseHideTimer = null;
let isConnected = false;

// ─── DOM Elements ───

const orb = document.getElementById('orb');
const orbLabel = document.getElementById('orb-label');
const orbCanvas = document.getElementById('orb-canvas');
const textPill = document.getElementById('text-pill');
const pillUser = document.getElementById('pill-user');
const pillResponse = document.getElementById('pill-response');
const chatHistory = document.getElementById('chat-messages');
const badge = document.getElementById('connection-badge');
const badgeText = document.getElementById('badge-text');
const settingsPanel = document.getElementById('settings-panel');
const settingsToggle = document.getElementById('settings-toggle');
const settingsClose = document.getElementById('settings-close');
const errorToast = document.getElementById('error-toast');
const errorText = document.getElementById('error-text');

// Settings controls
const sensitivitySlider = document.getElementById('setting-sensitivity');
const sensitivityValue = document.getElementById('sensitivity-value');
const speedSlider = document.getElementById('setting-tts-speed');
const speedValue = document.getElementById('speed-value');
const networkMode = document.getElementById('setting-network-mode');

// ─── State Management ───

function setState(newState) {
  currentState = newState;

  // Update orb class
  orb.className = newState;
  orbLabel.textContent = STATE_LABELS[newState] || newState;

  // Manage waveform
  if (newState === STATES.LISTENING) {
    startWaveform();
  } else {
    stopWaveform();
  }
}

// ─── Orb Click ───

orb.addEventListener('click', () => {
  if (currentState === STATES.SLEEPING || currentState === STATES.FOLLOW_UP) {
    setState(STATES.WAKE_DETECTED);
    if (window.hik) window.hik.triggerWake();
    setTimeout(() => {
      if (currentState === STATES.WAKE_DETECTED) setState(STATES.LISTENING);
    }, 500);
  }
});

// ─── Connection Badge ───

function updateConnectionBadge(connected, onlineMode = false) {
  isConnected = connected;
  if (!connected) {
    badge.className = 'badge disconnected';
    badgeText.textContent = 'Disconnected';
  } else if (onlineMode) {
    badge.className = 'badge online-mode';
    badgeText.textContent = 'Online Mode';
  } else {
    badge.className = 'badge offline-mode';
    badgeText.textContent = 'Offline Mode';
  }
}

// ─── Text Pill ───

function showTextPill(userText, responseText) {
  pillUser.textContent = userText || '';
  pillResponse.textContent = responseText || '';
  textPill.classList.remove('hidden');

  // Auto-hide after 8 seconds
  clearTimeout(responseHideTimer);
  responseHideTimer = setTimeout(() => {
    textPill.classList.add('hidden');
  }, 8000);
}

// ─── Chat History ───

function addChatMessage(text, isUser) {
  chatMessages.push({ text, isUser });
  if (chatMessages.length > MAX_CHAT) chatMessages.shift();

  const msgDiv = document.createElement('div');
  msgDiv.className = `chat-msg ${isUser ? 'user' : 'bot'}`;
  msgDiv.textContent = text;
  chatHistory.appendChild(msgDiv);

  // Auto-scroll
  chatHistory.parentElement.scrollTop = chatHistory.parentElement.scrollHeight;

  // Remove old messages from DOM
  while (chatHistory.children.length > MAX_CHAT) {
    chatHistory.removeChild(chatHistory.firstChild);
  }
}

// ─── Error Toast ───

function showError(message) {
  errorText.textContent = message;
  errorToast.classList.remove('hidden');
  setTimeout(() => errorToast.classList.add('hidden'), 5000);
}

// ─── Waveform Visualizer ───

const ctx = orbCanvas.getContext('2d');
let waveformAnimId = null;
let wavePhase = 0;

function startWaveform() {
  if (waveformAnimId) return;
  drawWaveform();
}

function stopWaveform() {
  if (waveformAnimId) {
    cancelAnimationFrame(waveformAnimId);
    waveformAnimId = null;
    ctx.clearRect(0, 0, orbCanvas.width, orbCanvas.height);
  }
}

function drawWaveform() {
  const w = orbCanvas.width;
  const h = orbCanvas.height;
  const cx = w / 2;
  const cy = h / 2;
  const radius = 75;

  ctx.clearRect(0, 0, w, h);
  ctx.beginPath();

  const points = 64;
  for (let i = 0; i <= points; i++) {
    const angle = (i / points) * Math.PI * 2;
    const noise = Math.sin(angle * 6 + wavePhase) * 5 +
                  Math.sin(angle * 3 + wavePhase * 1.5) * 3 +
                  Math.random() * 2;
    const r = radius + noise;
    const x = cx + Math.cos(angle) * r;
    const y = cy + Math.sin(angle) * r;

    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }

  ctx.closePath();
  ctx.strokeStyle = 'rgba(99, 102, 241, 0.4)';
  ctx.lineWidth = 2;
  ctx.stroke();

  wavePhase += 0.08;
  waveformAnimId = requestAnimationFrame(drawWaveform);
}

// ─── Settings ───

settingsToggle.addEventListener('click', () => {
  settingsPanel.classList.toggle('hidden');
});

settingsClose.addEventListener('click', () => {
  settingsPanel.classList.add('hidden');
});

sensitivitySlider.addEventListener('input', () => {
  const val = (sensitivitySlider.value / 100).toFixed(2);
  sensitivityValue.textContent = val;
  if (window.hik) window.hik.updateSettings({ sensitivity: parseFloat(val) });
});

speedSlider.addEventListener('input', () => {
  const val = (speedSlider.value / 100).toFixed(1);
  speedValue.textContent = val + 'x';
  if (window.hik) window.hik.updateSettings({ tts_speed: parseFloat(val) });
});

networkMode.addEventListener('change', () => {
  if (window.hik) window.hik.updateSettings({ network_mode: networkMode.value });
});

// ─── WebSocket Message Handler ───

function handleMessage(msg) {
  const { type, data } = msg;

  switch (type) {
    case 'state_change':
      const state = data.state;
      if (state && STATES[state.toUpperCase().replace(/-/g, '_')] || Object.values(STATES).includes(state)) {
        setState(state);
      }
      break;

    case 'chat':
      if (data.role === 'user') {
        addChatMessage(data.text, true);
        showTextPill(data.text, '');
      } else {
        addChatMessage(data.text, false);
        showTextPill(pillUser.textContent, data.text);
      }
      break;

    case 'error':
      showError(data.message || 'An error occurred');
      setState(STATES.ERROR);
      setTimeout(() => setState(STATES.SLEEPING), 3000);
      break;

    case 'status':
      if (data.network_mode) {
        networkMode.value = data.network_mode;
      }
      if (data.sensitivity !== undefined) {
        sensitivitySlider.value = Math.round(data.sensitivity * 100);
        sensitivityValue.textContent = data.sensitivity.toFixed(2);
      }
      if (data.tts_speed !== undefined) {
        speedSlider.value = Math.round(data.tts_speed * 100);
        speedValue.textContent = data.tts_speed.toFixed(1) + 'x';
      }
      updateConnectionBadge(true, data.online_mode);
      break;

    default:
      console.log('[HIK] Unknown message:', type, data);
  }
}

// ─── Wire Up Electron IPC ───

if (window.hik) {
  window.hik.onConnected(() => {
    updateConnectionBadge(true);
    console.log('[HIK] Connected to backend');
  });

  window.hik.onDisconnected(() => {
    updateConnectionBadge(false);
    console.log('[HIK] Disconnected from backend');
  });

  window.hik.onMessage((msg) => {
    handleMessage(msg);
  });

  window.hik.onWakeShortcut(() => {
    setState(STATES.WAKE_DETECTED);
    setTimeout(() => {
      if (currentState === STATES.WAKE_DETECTED) setState(STATES.LISTENING);
    }, 500);
  });
}

// ─── Initial State ───

setState(STATES.SLEEPING);
updateConnectionBadge(false);
console.log('[HIK] Renderer initialized');
