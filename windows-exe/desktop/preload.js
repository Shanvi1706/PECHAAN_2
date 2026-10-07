'use strict';

// Intentionally minimal. The UI is the same-origin React SPA served by the
// bundled backend; it talks to the API over relative fetch() and needs no
// privileged bridge. Kept as a placeholder for any future IPC.
const { contextBridge } = require('electron');

contextBridge.exposeInMainWorld('pehchan', {
  isDesktop: true,
  version: process.versions.electron,
});
