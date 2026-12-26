import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { LibraryOut } from '../../shared/api/client.ts';
import { LIBRARY, makeItem } from './__fixtures__/library.ts';
import { hofItem, makeEntry, makeHof, makeSession } from '../entry/__fixtures__/entry.ts';
import { OverCapTrimsProvider } from '../entry/OverCapTrimsProvider.tsx';
import { useRowActions } from './libraryApi.ts';
import { libraryQueryKey } from './useLibrary.ts';

describe('useRowActions', () => {
  it('reorders pins at once in the cache and saves the order', async () => {
    const first = makeItem({ title: 'First', pin_position: 0 });
    const second = makeItem({ title: 'Second', pin_position: 1 });
    const library: LibraryOut = {
      ...LIBRARY,
      groups: [{ key: 'backlog', label: 'Backlog', count: 2, items: [first, second] }],
    };
    const { calls } = fakeApi({ 'PUT /api/pins/order': {}, 'GET /api/library': library });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const key = libraryQueryKey({ medium: 'game' });
    client.setQueryData(key, library);
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );

    const { result } = renderHook(() => useRowActions(), { wrapper });
    act(() => {
      result.current.actions.reorderPins('backlog', [second.entry_id, first.entry_id]);
    });

    const cached = client.getQueryData<LibraryOut>(key);
    expect(cached?.groups[0]?.items.map((item) => item.title)).toEqual(['Second', 'First']);
    await waitFor(() => {
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: 'PUT',
          path: '/api/pins/order',
          body: { entry_ids: [second.entry_id, first.entry_id] },
        }),
      );
    });
  });

  it('a status edit marks the cached entry page and dashboards stale (S13.11)', async () => {
    const entry = makeEntry({ id: 'e-1', sessions: [makeSession({ id: 's-1', sequence: 0 })] });
    fakeApi({
      'PATCH /api/sessions/*': entry,
      'GET /api/library': LIBRARY,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const cachedKeys = [
      ['entry', 'e-1'],
      ['hall-of-fame', 'game'],
      ['dashboards', 'widget'],
    ];
    for (const key of cachedKeys) {
      client.setQueryData(key, {});
    }
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useRowActions(), { wrapper });

    act(() => {
      result.current.actions.setStatus(makeItem({ entry_id: 'e-1' }), 'finished');
    });
    await waitFor(() => {
      for (const key of cachedKeys) {
        expect(client.getQueryState(key)?.isInvalidated).toBe(true);
      }
    });
  });

  it('rates inline: writes the session the row names (S13.3, ADR-0027)', async () => {
    const { calls } = fakeApi({
      'PATCH /api/sessions/*': makeEntry(),
      'GET /api/library': LIBRARY,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useRowActions(), { wrapper });

    act(() => {
      const item = makeItem({ session_id: 's-shown', rated_session_id: 's-rated' });
      result.current.actions.setRating(item, 'enjoyment', 4.5);
    });
    await waitFor(() => {
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: 'PATCH',
          path: '/api/sessions/s-rated',
          body: { enjoyment: 4.5, confirm_split: false },
        }),
      );
    });
    expect(
      calls.some((call) => call.method === 'GET' && call.path.startsWith('/api/entries')),
    ).toBe(false);
  });

  it('a status edit that leaves a ❤️ list over its cap opens the trim (stage 51)', async () => {
    const two = [0, 1].map((i) => ({ ...hofItem(i), session_id: `s-top-${String(i)}` }));
    const overCap = {
      period_id: 'p-2024',
      period_name: '2024',
      message: '❤️ 2024 holds 2, over its cap of 1',
      reason: 'over_cap',
      candidates: two,
      cap: 1,
      n: 2,
    };
    const { calls } = fakeApi({
      'PATCH /api/sessions/*': { ...makeEntry(), over_cap_periods: [overCap] },
      'POST /api/hall-of-fame/period-favourites/p-2024/trim': makeHof(),
      'GET /api/hall-of-fame': makeHof(),
      'GET /api/library': LIBRARY,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    function Row() {
      const { actions } = useRowActions();
      return (
        <button
          type="button"
          onClick={() => {
            actions.setStatus(makeItem({ session_id: 's-2024' }), 'dropped');
          }}
        >
          Drop
        </button>
      );
    }
    render(
      <QueryClientProvider client={client}>
        <OverCapTrimsProvider>
          <Row />
        </OverCapTrimsProvider>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Drop' }));
    const dialog = await screen.findByRole('dialog', { name: /❤️ 2024 is over its cap/ });
    fireEvent.click(within(dialog).getByRole('checkbox', { name: '1. Top 0' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove 1' }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    const writes = calls.filter((call) => call.method !== 'GET');
    expect(writes.map((call) => call.path)).toEqual([
      '/api/sessions/s-2024',
      '/api/hall-of-fame/period-favourites/p-2024/trim',
    ]);
    expect(writes[1]?.body).toEqual({ medium: 'game', session_ids: ['s-top-0'] });
  });
});
