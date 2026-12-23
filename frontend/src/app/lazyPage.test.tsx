import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { LazyBoundary } from './LazyBoundary.tsx';
import { RELOAD_KEY, RELOAD_WINDOW_MS, lazyPage, reloadForStaleChunk } from './lazyPage.ts';

function memoryStorage() {
  const values = new Map<string, string>();
  return {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => {
      values.set(key, value);
    },
  };
}

describe('stale chunks after a rebuild (dashboard freeze fix, 23/12/2026)', () => {
  it('reloads once, then not again within the window', () => {
    const storage = memoryStorage();
    const reload = vi.fn();
    let now = 1_000_000;
    const deps = { storage, reload, now: () => now };

    expect(reloadForStaleChunk(deps)).toBe(true);
    expect(storage.getItem(RELOAD_KEY)).toBe('1000000');
    now += 5_000;
    expect(reloadForStaleChunk(deps)).toBe(false);
    now += RELOAD_WINDOW_MS;
    expect(reloadForStaleChunk(deps)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
    expect(reloadForStaleChunk({ storage: null, reload, now: () => now })).toBe(false);
  });

  it('shows a reload page instead of unmounting the app when the chunk stays missing', async () => {
    const storage = memoryStorage();
    storage.setItem(RELOAD_KEY, String(Date.now())); // a reload was just tried
    const reload = vi.fn();
    const Broken = lazyPage(() => Promise.reject(new TypeError('Failed to fetch module')), {
      storage,
      reload,
      now: () => Date.now(),
    });
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    render(
      <>
        <nav>Sidebar</nav>
        <LazyBoundary>
          <Broken />
        </LazyBoundary>
      </>,
    );
    expect(await screen.findByRole('heading', { name: "This page couldn't load" })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Reload' })).toBeInTheDocument();
    expect(screen.getByText('Sidebar')).toBeInTheDocument(); // the rest of the app stays
    expect(reload).not.toHaveBeenCalled();
    consoleError.mockRestore();
  });

  it('reloads instead of erroring on the first failure', async () => {
    const reload = vi.fn();
    const Broken = lazyPage(() => Promise.reject(new TypeError('Failed to fetch module')), {
      storage: memoryStorage(),
      reload,
      now: () => Date.now(),
    });
    render(
      <LazyBoundary>
        <Broken />
      </LazyBoundary>,
    );
    await vi.waitFor(() => {
      expect(reload).toHaveBeenCalledTimes(1);
    });
    expect(screen.getByText('Loading…')).toBeInTheDocument();
  });
});
