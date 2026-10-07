'use strict';

const { app, BrowserWindow, dialog, shell } = require('electron');
const { spawn, execFile } = require('child_process');
const http = require('http');
const net = require('net');
const path = require('path');
const fs = require('fs');

// ── Single-instance lock: a second launch focuses the existing window ─────────
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
}

let backendProc = null;
let backendPort = 0;
let mainWindow = null;
let loadingWindow = null;
let shuttingDown = false;

const isDev = !app.isPackaged;

// ── Resolve bundled paths ─────────────────────────────────────────────────────
function backendDir() {
  // Packaged: extraResources copies the PyInstaller folder to resources/backend.
  // Dev:      allow PEHCHAN_BACKEND_DIR to point at build/dist/pehchan-backend.
  if (isDev) {
    return process.env.PEHCHAN_BACKEND_DIR ||
      path.join(__dirname, '..', 'build', 'dist', 'pehchan-backend');
  }
  return path.join(process.resourcesPath, 'backend');
}

// Windows uses pehchan-backend.exe directly.
function backendExe() {
  return path.join(backendDir(), 'pehchan-backend.exe');
}

// ── Pick a free localhost port ────────────────────────────────────────────────
function findFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

// ── Wait until GET /health returns 200 (backend ready) ───────────────────────
function waitForHealth(port, timeoutMs = 120000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const tick = () => {
      const req = http.get(
        { host: '127.0.0.1', port, path: '/health', timeout: 2000 },
        (res) => {
          res.resume();
          if (res.statusCode === 200) return resolve();
          retry();
        }
      );
      req.on('error', retry);
      req.on('timeout', () => { req.destroy(); retry(); });
    };
    const retry = () => {
      if (Date.now() > deadline) {
        return reject(new Error('Backend did not become ready in time.'));
      }
      setTimeout(tick, 500);
    };
    tick();
  });
}

// ── Launch the bundled backend ────────────────────────────────────────────────
async function startBackend() {
  backendPort = await findFreePort();
  const exe = backendExe();

  if (!fs.existsSync(exe)) {
    throw new Error(`Backend executable not found:\n${exe}`);
  }

  const env = Object.assign({}, process.env, {
    PORT: String(backendPort),
    HOST: '127.0.0.1',
    // PyInstaller 6.x onedir puts bundled data in _internal/ next to the exe.
    PEHCHAN_RESOURCE_DIR: path.join(backendDir(), '_internal'),
    // Writable per-user data (DB, instance config, snapshots).
    PEHCHAN_DATA_DIR: app.getPath('userData'),
  });

  backendProc = spawn(exe, [], {
    cwd: backendDir(),
    env,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  backendProc.stdout.on('data', (d) => process.stdout.write(`[backend] ${d}`));
  backendProc.stderr.on('data', (d) => process.stderr.write(`[backend] ${d}`));

  backendProc.on('exit', (code) => {
    backendProc = null;
    if (!shuttingDown) {
      dialog.showErrorBox(
        'PECHAAN',
        `The PECHAAN service stopped unexpectedly (exit code ${code}).`
      );
      app.quit();
    }
  });

  await waitForHealth(backendPort);
}

// ── Stop the backend (kill the whole process tree on Windows) ────────────────
function stopBackend() {
  if (!backendProc) return;
  const pid = backendProc.pid;
  backendProc = null;
  if (process.platform === 'win32') {
    try {
      execFile('taskkill', ['/pid', String(pid), '/T', '/F']);
    } catch (_) { /* ignore */ }
  } else {
    try { process.kill(pid, 'SIGTERM'); } catch (_) { /* ignore */ }
  }
}

// ── Windows ───────────────────────────────────────────────────────────────────
function createLoadingWindow() {
  loadingWindow = new BrowserWindow({
    width: 480,
    height: 360,
    frame: false,
    transparent: true,   // frosted-glass panel is drawn by loading.html's CSS
    hasShadow: false,    // the panel draws its own soft shadow
    resizable: false,
    center: true,
    show: true,
    icon: path.join(__dirname, 'icons', 'logo.ico'),
    webPreferences: { contextIsolation: true },
  });
  loadingWindow.loadFile(path.join(__dirname, 'loading.html'));
}

function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 960,
    minHeight: 640,
    show: false,
    backgroundColor: '#0b1220',
    icon: path.join(__dirname, 'icons', 'logo.ico'),
    title: 'PECHAAN',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  // Open external links in the system browser, not inside the app.
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: 'deny' };
  });

  mainWindow.loadURL(`http://127.0.0.1:${backendPort}/`);

  mainWindow.once('ready-to-show', () => {
    if (loadingWindow) { loadingWindow.close(); loadingWindow = null; }
    mainWindow.show();
  });

  mainWindow.on('closed', () => { mainWindow = null; });
}

// ── App lifecycle ─────────────────────────────────────────────────────────────
app.on('second-instance', () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  }
});

app.whenReady().then(async () => {
  createLoadingWindow();
  try {
    await startBackend();
    createMainWindow();
  } catch (err) {
    if (loadingWindow) { loadingWindow.close(); loadingWindow = null; }
    dialog.showErrorBox('PECHAAN — failed to start', String(err && err.message || err));
    stopBackend();
    app.quit();
  }
});

// Closing the window stops the backend and quits the app entirely.
app.on('window-all-closed', () => {
  app.quit();
});

app.on('before-quit', () => {
  shuttingDown = true;
  stopBackend();
});

// Safety net: ensure no orphaned backend if the process is killed.
process.on('exit', stopBackend);
