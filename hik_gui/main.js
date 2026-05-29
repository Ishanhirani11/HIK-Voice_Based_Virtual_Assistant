/**
 * HIK — Electron Main Process
 * Transparent, frameless, always-on-top overlay window.
 * System tray icon + global keyboard shortcut.
 * WebSocket client → Python backend.
 */

const { app, BrowserWindow, Tray, Menu, globalShortcut, ipcMain, nativeImage } = require('electron');
const path = require('path');
const WebSocket = require('ws');

let mainWindow = null;
let tray = null;
let ws = null;
let wsReconnectTimer = null;

const WS_URL = 'ws://127.0.0.1:8765';

// ─── Window ───

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 400,
    height: 600,
    x: 50,
    y: 100,
    transparent: true,
    frame: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    hasShadow: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.loadFile(path.join(__dirname, 'index.html'));
  mainWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });

  // Make transparent areas click-through
  mainWindow.setIgnoreMouseEvents(false);

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

// ─── System Tray ───

function createTray() {
  // Create a simple tray icon (16x16 colored circle)
  const icon = nativeImage.createFromBuffer(createTrayIcon());
  tray = new Tray(icon.resize({ width: 16, height: 16 }));

  const contextMenu = Menu.buildFromTemplate([
    { label: 'Show HIK', click: () => mainWindow && mainWindow.show() },
    { label: 'Hide HIK', click: () => mainWindow && mainWindow.hide() },
    { type: 'separator' },
    { label: 'Quit', click: () => app.quit() },
  ]);

  tray.setToolTip('HIK Voice Assistant');
  tray.setContextMenu(contextMenu);

  tray.on('click', () => {
    if (mainWindow) {
      mainWindow.isVisible() ? mainWindow.hide() : mainWindow.show();
    }
  });
}

function createTrayIcon() {
  // Generate a 16x16 PNG icon (blue circle) programmatically
  // This is a minimal 16x16 RGBA PNG
  const size = 16;
  const data = Buffer.alloc(size * size * 4);
  const cx = size / 2, cy = size / 2, r = 6;

  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const idx = (y * size + x) * 4;
      const dist = Math.sqrt((x - cx) ** 2 + (y - cy) ** 2);
      if (dist <= r) {
        data[idx] = 99;     // R
        data[idx + 1] = 102; // G
        data[idx + 2] = 241; // B
        data[idx + 3] = 255; // A
      } else {
        data[idx + 3] = 0; // transparent
      }
    }
  }

  return nativeImage.createFromBuffer(data, { width: size, height: size }).toPNG();
}

// ─── WebSocket Client ───

function connectWebSocket() {
  if (ws && ws.readyState === WebSocket.OPEN) return;

  try {
    ws = new WebSocket(WS_URL);

    ws.on('open', () => {
      console.log('[WS] Connected to Python backend');
      if (mainWindow) {
        mainWindow.webContents.send('ws-connected');
      }
      clearReconnectTimer();
    });

    ws.on('message', (data) => {
      try {
        const msg = JSON.parse(data.toString());
        if (mainWindow) {
          mainWindow.webContents.send('ws-message', msg);
        }
      } catch (e) {
        console.error('[WS] Parse error:', e);
      }
    });

    ws.on('close', () => {
      console.log('[WS] Disconnected');
      if (mainWindow) {
        mainWindow.webContents.send('ws-disconnected');
      }
      scheduleReconnect();
    });

    ws.on('error', (err) => {
      console.error('[WS] Error:', err.message);
      scheduleReconnect();
    });
  } catch (e) {
    scheduleReconnect();
  }
}

function scheduleReconnect() {
  clearReconnectTimer();
  wsReconnectTimer = setTimeout(connectWebSocket, 3000);
}

function clearReconnectTimer() {
  if (wsReconnectTimer) {
    clearTimeout(wsReconnectTimer);
    wsReconnectTimer = null;
  }
}

function sendToBackend(type, data = {}) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type, data }));
  }
}

// ─── IPC Handlers ───

ipcMain.on('send-to-backend', (event, { type, data }) => {
  sendToBackend(type, data);
});

ipcMain.on('wake-trigger', () => {
  sendToBackend('wake_trigger');
});

ipcMain.on('settings-change', (event, settings) => {
  sendToBackend('settings_change', settings);
});

// ─── App Lifecycle ───

app.whenReady().then(() => {
  createWindow();
  createTray();

  // Global shortcut: Cmd+Shift+Space (Mac) / Ctrl+Shift+Space (Win)
  const shortcut = process.platform === 'darwin' ? 'CommandOrControl+Shift+Space' : 'Ctrl+Shift+Space';
  globalShortcut.register(shortcut, () => {
    sendToBackend('wake_trigger');
    if (mainWindow) {
      mainWindow.show();
      mainWindow.webContents.send('wake-shortcut');
    }
  });

  // Connect to Python backend
  connectWebSocket();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('activate', () => {
  if (!mainWindow) createWindow();
});

app.on('will-quit', () => {
  globalShortcut.unregisterAll();
  clearReconnectTimer();
  if (ws) ws.close();
});
