import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import { jobStarted, makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import type { ToCheckOut } from '../../shared/api/client.ts';
import { makeEntry } from '../entry/__fixtures__/entry.ts';
import { makeCandidate, makeCover } from './__fixtures__/covers.ts';
import { ToCheckPage } from './ToCheckPage.tsx';

function item(n: number): ToCheckOut {
  return {
    cover: makeCover({ id: `c-${String(n)}`, entry_id: `e-${String(n)}`, to_check: true }),
    title: `Game ${String(n)}`,
    year: 2000 + n,
  };
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ToCheckPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function stubQueue(handled: Set<string>, extra: Record<string, unknown> = {}) {
  return fakeApi({
    'GET /api/covers/to-check': () =>
      [item(1), item(2)].filter((queued) => !handled.has(queued.cover.id)),
    'GET /api/entries/*': makeEntry(),
    'GET /api/library': { groups: [] },
    ...(extra as Record<string, object>),
  });
}

describe('ToCheckPage', () => {
  it('steps through the queue: accept, skip, then nothing left', async () => {
    const handled = new Set<string>();
    const { calls } = stubQueue(handled, {
      'POST /api/entries/e-1/cover/accept': () => {
        handled.add('c-1');
        return item(1).cover;
      },
    });
    renderPage();

    const first = await screen.findByRole('article', { name: 'Game 1' });
    expect(screen.getByText('2 to check')).toBeInTheDocument();
    expect(within(first).getByRole('img', { name: 'Original image' })).toHaveAttribute(
      'src',
      '/api/covers/c-1/original',
    );
    fireEvent.click(within(first).getByRole('button', { name: 'Accept' }));

    const second = await screen.findByRole('article', { name: 'Game 2' });
    expect(calls.find((call) => call.method === 'POST')?.body).toEqual({ cover_id: 'c-1' });
    fireEvent.click(within(second).getByRole('button', { name: 'Skip' }));

    expect(await screen.findByText(/Nothing left to check/)).toBeInTheDocument();
    expect(screen.getByText('0 to check · 1 skipped')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Show skipped' }));
    expect(await screen.findByRole('article', { name: 'Game 2' })).toBeInTheDocument();
  });

  it('re-crops by hand at the entry medium ratio', async () => {
    const { calls } = stubQueue(new Set(), {
      'POST /api/entries/e-1/cover/recrop': jobStarted(),
      'GET /api/jobs/j-1': makeJob({ result: { cover_id: 'c-1' } }),
    });
    renderPage();

    const button = await screen.findByRole('button', { name: 'Re-crop by hand' });
    await waitFor(() => {
      expect(button).toBeEnabled();
    });
    fireEvent.click(button);
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Crop' }));

    await waitFor(() => {
      expect(calls.find((call) => call.method === 'POST')?.body).toEqual({
        cover_id: 'c-1',
        box: [240, 0, 1680, 1080],
      });
    });
  });

  it('chooses another candidate for the item', async () => {
    const { calls } = stubQueue(new Set(), {
      'GET /api/entries/e-1/cover/candidates': { candidates: [makeCandidate()], warnings: [] },
      'POST /api/entries/e-1/cover/choose': jobStarted(),
      'GET /api/jobs/j-1': makeJob({ result: { cover_id: 'c-9' } }),
    });
    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: 'Choose another' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Use this' }));

    await waitFor(() => {
      expect(calls.find((call) => call.method === 'POST')?.body).toEqual({
        url: 'https://cdn.example/hero.jpg',
      });
    });
  });
});
