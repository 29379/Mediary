import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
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
        <SettingsPage />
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
});
