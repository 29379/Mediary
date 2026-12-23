import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { Preferences } from '../../shared/api/client.ts';
import { SettingsPage } from './SettingsPage.tsx';

const SETTINGS: Preferences = {
  title_first: 'original',
  hof_caps: { game: { all_time: 10, period: 10 } },
};

describe('SettingsPage', () => {
  it('saves the title shown first and refetches the other data', async () => {
    const { calls } = fakeApi({
      'GET /api/settings': SETTINGS,
      'PUT /api/settings': (call: { body: unknown }) => call.body as object,
      'GET /api/library': { groups: [] },
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(['library', 'game'], { groups: [] });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const select = await screen.findByRole('combobox', { name: /Title shown first/ });
    expect(select).toHaveValue('original');
    fireEvent.change(select, { target: { value: 'polish' } });

    expect(await screen.findByRole('status')).toHaveTextContent('Saved.');
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
      ...SETTINGS,
      title_first: 'polish',
    });
    expect(screen.getByRole('combobox', { name: /Title shown first/ })).toHaveValue('polish');
    expect(client.getQueryState(['library', 'game'])?.isInvalidated).toBe(true);
  });

  it('credits TMDB, RAWG and TVmaze (stages 26, 38)', () => {
    fakeApi({ 'GET /api/settings': SETTINGS });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <SettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const credits = screen.getByRole('region', { name: 'Credits' });
    expect(credits).toHaveTextContent('This product uses the TMDB API');
    expect(credits).toHaveTextContent('Game data from RAWG');
    expect(credits).toHaveTextContent('TV data from TVmaze (CC BY-SA)');
    expect(credits.querySelectorAll('li')).toHaveLength(3); // tmdb_movie and tmdb_tv share one
  });
});
