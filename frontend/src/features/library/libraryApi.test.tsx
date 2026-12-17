import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { LibraryOut } from '../../shared/api/client.ts';
import { LIBRARY, makeItem } from './__fixtures__/library.ts';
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
});
