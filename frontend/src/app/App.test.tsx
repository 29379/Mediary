import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { stubViewport } from '../shared/ui/__fixtures__/matchMedia.ts';
import { AppRoutes } from './App.tsx';

function renderAt(path: string) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(Response.json({ detail: 'offline' }, { status: 503 }))),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('App shell', () => {
  it('shows the sidebar on desktop', () => {
    stubViewport(1280);
    renderAt('/settings');

    const nav = screen.getByRole('navigation', { name: 'Main' });
    expect(
      within(nav)
        .getAllByRole('link')
        .map((link) => link.textContent),
    ).toEqual([
      '▤Library',
      '◔Dashboards',
      '≡Tier lists',
      '★Wanted',
      '⚑Covers to check',
      '◫Side datasets',
      '☺Friends',
      '⚄Pick party',
      '⇩Import',
      '⚙Settings',
    ]);
    expect(screen.getByRole('heading', { name: 'Settings' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: /Settings/ })).toHaveClass('active');
  });

  it('shows bottom tabs on the phone, and More lists the rest', () => {
    stubViewport(390);
    renderAt('/more');

    const nav = screen.getByRole('navigation', { name: 'Main' });
    expect(
      within(nav)
        .getAllByRole('link')
        .map((link) => link.textContent),
    ).toEqual(['▤Library', '＋Quick-add', '◔Dashboards', '⋯More']);
    expect(screen.getByRole('link', { name: /Tier lists/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Covers to check/ })).toHaveAttribute(
      'href',
      '/covers/to-check',
    );
  });

  it('opens the games library from the root', () => {
    stubViewport(1280);
    renderAt('/');

    expect(screen.getByRole('link', { name: 'Games' })).toHaveClass('active');
  });

  it('starts dark and toggles to light', () => {
    stubViewport(1280);
    renderAt('/settings');

    expect(document.documentElement.dataset.theme).toBe('dark');
    fireEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }));
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(window.localStorage.getItem('mediary.theme')).toBe('light');
  });
});
