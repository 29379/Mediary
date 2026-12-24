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
  build: {
    // Vendor code in its own long-cached chunks, so no chunk passes Vite's 500 kB warning
    // (beta round, P.2 / K.17). Groups match package folders; the app code stays as split by
    // the lazy pages.
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'zrender', test: /node_modules[\\/]zrender[\\/]/ },
            { name: 'echarts', test: /node_modules[\\/]echarts[\\/]/ },
            {
              name: 'react',
              test: /node_modules[\\/](react|react-dom|scheduler|react-router)[\\/]/,
            },
            { name: 'vendor', test: /node_modules[\\/]/ },
          ],
        },
      },
    },
  },
  server: {
    proxy: Object.fromEntries(SERVER_PATHS.map((path) => [path, backendUrl])),
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
  },
});
