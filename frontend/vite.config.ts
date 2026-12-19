import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';
import { defineConfig } from 'vitest/config';

import { NAVIGATE_FALLBACK_DENYLIST, SERVER_PATHS } from './src/app/serverPaths.ts';

// The backend's default port (backend/src/mediary/config/defaults.toml).
const backendUrl = process.env.MEDIARY_BACKEND_URL ?? 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [
    react(),
    // Installable app. The service worker caches the app shell only: never /api data or covers.
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'apple-touch-icon.png'],
      manifest: {
        name: 'Mediary',
        short_name: 'Mediary',
        description: 'Personal media tracker',
        lang: 'en',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        background_color: '#121418',
        theme_color: '#121418',
        icons: [
          { src: 'icon-192.png', sizes: '192x192', type: 'image/png' },
          { src: 'icon-512.png', sizes: '512x512', type: 'image/png' },
          {
            src: 'icon-maskable-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable',
          },
        ],
      },
      workbox: {
        globPatterns: ['**/*.{js,css,html,svg,png,webmanifest}'],
        navigateFallback: 'index.html',
        navigateFallbackDenylist: NAVIGATE_FALLBACK_DENYLIST,
        cleanupOutdatedCaches: true,
      },
    }),
  ],
  server: {
    proxy: Object.fromEntries(SERVER_PATHS.map((path) => [path, backendUrl])),
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
  },
});
