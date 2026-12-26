import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import { hofItem, makeEntry, makeHof } from '../entry/__fixtures__/entry.ts';
import { OverCapTrimsProvider } from '../entry/OverCapTrimsProvider.tsx';
import { useSaveSession } from './reviewApi.ts';

describe('useSaveSession', () => {
  it('opens the trim when a tidied session leaves a ❤️ list over its cap (stage 51)', async () => {
    const two = [0, 1].map((i) => ({ ...hofItem(i), session_id: `s-top-${String(i)}` }));
    fakeApi({
      'PATCH /api/sessions/*': {
        ...makeEntry(),
        over_cap_periods: [
          {
            period_id: 'p-2024',
            period_name: '2024',
            message: '❤️ 2024 holds 2, over its cap of 1',
            reason: 'over_cap',
            candidates: two,
            cap: 1,
            n: 2,
          },
        ],
      },
      'GET /api/hall-of-fame': makeHof(),
    });
    function Row() {
      const save = useSaveSession();
      return (
        <button
          type="button"
          onClick={() => {
            save.mutate({ sessionId: 's-1', body: { period_id: 'p-2024', confirm_split: false } });
          }}
        >
          Save
        </button>
      );
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <OverCapTrimsProvider>
          <Row />
        </OverCapTrimsProvider>
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    expect(await screen.findByRole('dialog', { name: /❤️ 2024 is over its cap/ })).toBeVisible();
  });
});
