import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { LibraryOut } from '../../shared/api/client.ts';
import { LIBRARY, makeItem } from './__fixtures__/library.ts';
import { makeEntry, makeSession } from '../entry/__fixtures__/entry.ts';
import { ratedSessionId, useRowActions } from './libraryApi.ts';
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
      'GET /api/entries/*': entry,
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

  it('rates inline: writes the session the row shows, the latest rated one (S13.3)', async () => {
    const rated = makeSession({ id: 's-rated', sequence: 0, quality: 4, enjoyment: 3 });
    const replay = makeSession({
      id: 's-replay',
      sequence: 1,
      status: 'backlog',
      quality: null,
      enjoyment: null,
    });
    const entry = makeEntry({ id: 'e-1', sessions: [replay, rated] });
    const { calls } = fakeApi({
      'GET /api/entries/*': entry,
      'PATCH /api/sessions/*': entry,
      'GET /api/library': LIBRARY,
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useRowActions(), { wrapper });

    act(() => {
      result.current.actions.setRating(makeItem({ entry_id: 'e-1' }), 'enjoyment', 4.5);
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
  });
});

describe('ratedSessionId', () => {
  const session = (id: string, sequence: number, quality: number | null = null) => ({
    id,
    sequence,
    quality,
    enjoyment: null,
  });

  it('picks the latest rated session, else the latest one', () => {
    expect(ratedSessionId([session('a', 0, 3), session('b', 1, 4), session('c', 2)])).toBe('b');
    expect(ratedSessionId([session('a', 0), session('b', 1)])).toBe('b');
    expect(ratedSessionId([])).toBeUndefined();
  });
});
