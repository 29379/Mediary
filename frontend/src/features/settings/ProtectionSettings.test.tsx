import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { Preferences } from '../../shared/api/client.ts';
import { SettingsPage } from './SettingsPage.tsx';

const SETTINGS: Preferences = {
  title_first: 'original',
  hof_caps: { game: { all_time: 10, period_step: 4, period_min: 1, period_max: 10 } },
  protected_by_default: {},
};

const DELETED = {
  id: 'd-1',
  medium: 'game',
  title: 'Portal 2',
  year: 2011,
  keys: ['id:steam:620'],
  deleted_at: '2026-12-25T21:04:00',
};

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Settings → Protection (stage 48)', () => {
  it('saves a MEDIUM default and keeps the rest of the settings', async () => {
    const { calls } = fakeApi({
      'GET /api/settings': SETTINGS,
      'PUT /api/settings': (call: { body: unknown }) => call.body as object,
      'GET /api/deleted-entries': [],
    });
    renderPage();

    const box = await screen.findByRole('checkbox', { name: 'Protect new movies entries' });
    expect(box).not.toBeChecked();
    expect(await screen.findByText('Nothing deleted.')).toBeInTheDocument();
    fireEvent.click(box);

    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
        ...SETTINGS,
        protected_by_default: { film: true },
      });
    });
  });

  it('lists the deleted entries and restores one', async () => {
    const { calls } = fakeApi({
      'GET /api/settings': SETTINGS,
      'GET /api/deleted-entries': [DELETED],
      'POST /api/deleted-entries/d-1/restore': new Response(null, { status: 204 }),
    });
    renderPage();

    const list = await screen.findByRole('list', { name: 'Deleted by you' });
    expect(list).toHaveTextContent('Portal 2 (2011) · Games · deleted 25/12/2026');
    fireEvent.click(within(list).getByRole('button', { name: 'Restore' }));

    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path.endsWith('/restore'))).toBe(true);
    });
  });
});
