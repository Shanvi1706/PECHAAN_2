import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  css: {
    postcss: './postcss.config.js',
  },
  server: {
    port: 5173,
    proxy: {
      // Bulk xlsx/photo-folder import — can process hundreds of rows/images
      // sequentially, disable the proxy timeout like /analyze-video. Must be
      // listed before the generic '/persons' entry below so it matches first.
      '/persons/import': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        timeout: 0,
        proxyTimeout: 0,
      },
      '/persons':    { target: 'http://localhost:8000', changeOrigin: true },
      '/recognize':  { target: 'http://localhost:8000', changeOrigin: true },
      '/detections': { target: 'http://localhost:8000', changeOrigin: true },
      '/health':     { target: 'http://localhost:8000', changeOrigin: true },
      '/config':     { target: 'http://localhost:8000', changeOrigin: true },
      '/system':     { target: 'http://localhost:8000', changeOrigin: true },
      '/api':        { target: 'http://localhost:8000', changeOrigin: true },
      '/snapshot':   { target: 'http://localhost:8000', changeOrigin: true },
      '/storage':    { target: 'http://localhost:8000', changeOrigin: true },
      '/retention':  { target: 'http://localhost:8000', changeOrigin: true },
      // Video analysis — long-running upload, disable proxy timeout
      '/analyze-video': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        timeout: 0,
        proxyTimeout: 0,
      },
      // Live camera frames over WebSocket (see components/LiveStream.jsx)
      '/ws': { target: 'ws://localhost:8000', ws: true, changeOrigin: true },
      // MJPEG stream — disable response buffering so frames arrive in real-time
      '/stream': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        selfHandleResponse: false,
      },
      '/cameras': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'dist',
  },
})
