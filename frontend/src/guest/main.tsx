// The PICK PARTY guest page entry (vite.guest.config.ts). It must import nothing of the main
// app but `features/pick-party/play/` (checked by guestBundle.test.ts), and registers no
// service worker.
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import '../features/pick-party/play/play.css';
import './guest.css';
import { GuestApp } from './GuestApp.tsx';

const root = document.getElementById('root');
if (!root) {
  throw new Error('Missing #root element');
}

createRoot(root).render(
  <StrictMode>
    <div className="pp-play pp-guest">
      <GuestApp />
    </div>
  </StrictMode>,
);
