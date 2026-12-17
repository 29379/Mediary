import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './app/App.tsx';
import { applyTheme, storedTheme } from './shared/theme/theme.ts';
import './shared/theme/theme.css';

const root = document.getElementById('root');
if (!root) {
  throw new Error('Missing #root element');
}

// Set the theme before the first paint, so a light-theme user sees no dark flash.
applyTheme(storedTheme());

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
