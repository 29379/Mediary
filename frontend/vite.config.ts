import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// The backend's default port (backend/src/mediary/config/defaults.toml).
const backendUrl = process.env.MEDIARY_BACKEND_URL ?? 'http://127.0.0.1:8765';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': backendUrl,
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
  },
});
