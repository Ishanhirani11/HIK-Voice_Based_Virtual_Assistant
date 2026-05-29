/**
 * HIK — Electron Preload Script
 * Context bridge exposing safe IPC API to the renderer.
 */

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('hik', {
  // ─── Backend Communication ───
  sendToBackend: (type, data = {}) => {
    ipcRenderer.send('send-to-backend', { type, data });
  },

  triggerWake: () => {
    ipcRenderer.send('wake-trigger');
  },

  updateSettings: (settings) => {
    ipcRenderer.send('settings-change', settings);
  },

  // ─── Event Listeners ───
  onConnected: (callback) => {
    ipcRenderer.on('ws-connected', () => callback());
  },

  onDisconnected: (callback) => {
    ipcRenderer.on('ws-disconnected', () => callback());
  },

  onMessage: (callback) => {
    ipcRenderer.on('ws-message', (event, msg) => callback(msg));
  },

  onWakeShortcut: (callback) => {
    ipcRenderer.on('wake-shortcut', () => callback());
  },
});
