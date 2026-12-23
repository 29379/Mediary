// The PICK PARTY guest page (stage 44): its own small build, served by the guest listener at
// /p/{token}/ (backend/src/mediary/pick_party/guest.py). Relative URLs (`base: './'`), no PWA,
// no service worker and no main-app code; it goes to dist/guest/ after the main build.
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  base: './',
  publicDir: false, // the app's icons and manifest are not the guest page's
  build: {
    outDir: 'dist/guest',
    emptyOutDir: true,
    rollupOptions: { input: 'guest.html' },
  },
});
