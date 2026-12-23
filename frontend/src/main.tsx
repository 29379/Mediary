import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { registerSW } from 'virtual:pwa-register';

import { App } from './app/App.tsx';
import { applyTheme, storedTheme } from './shared/theme/theme.ts';
import './shared/theme/theme.css';

const root = document.getElementById('root');
if (!root) {
  throw new Error('Missing #root element');
}

// Set the theme before the first paint, so a light-theme user sees no dark flash.
applyTheme(storedTheme());

// The service worker (PWA). After a rebuild the first load still runs the cached old app; in
// autoUpdate mode this reloads the page once the new worker takes over, so an old frontend
// never keeps talking to a newer backend (23/12/2026).
registerSW({ immediate: true });

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
