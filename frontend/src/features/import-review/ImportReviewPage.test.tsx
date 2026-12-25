import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import { jobStarted, makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import type { ReviewItem, TidySession } from '../../shared/api/client.ts';
import { makeHit, searchOut } from '../quick-add/__fixtures__/search.ts';
import { ImportReviewPage } from './ImportReviewPage.tsx';

function makeItem(overrides: Partial<ReviewItem> = {}): ReviewItem {
  return {
    id: 'r-1',
    importer: 'enrichment',
    kind: 'match',
    source_key: 'w-1',
    title: 'Hades',
    payload: { work_id: 'w-1', title: 'Hades', year: 2018 },
    candidates: [
      { source: 'steam', source_id: '1145360', title: 'Hades', year: 2020, score: 0.9 },
      { source: 'wikidata', source_id: 'Q1', title: 'Hades II', year: 2025, score: 0.7 },
    ],
    state: 'open',
    choice: null,
    resolved_at: null,
    created_at: '2026-12-17T10:00:00',
    ...overrides,
  };
}

const CONFLICT = makeItem({
  id: 'r-2',
  importer: 'spreadsheet',
  kind: 'conflict',
  title: 'Celeste: rating',
  payload: {},
  candidates: [
    { source: 'spreadsheet', value: 8 },
    { source: 'rawg', value: 9 },
  ],
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ImportReviewPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function stubQueue(open: ReviewItem[], extra: Record<string, object> = {}) {
  const resolved = new Set<string>();
  return fakeApi({
    'GET /api/import-review': () => open.filter((item) => !resolved.has(item.id)),
    'POST /api/import-review/*/resolve': (call: { path: string }) => {
      const id = call.path.split('/')[3] ?? '';
      resolved.add(id);
      return makeItem({ id, state: 'picked' });
    },
    'GET /api/import-review/sessions': [],
    'GET /api/periods': [],
    ...extra,
  });
}

function resolveBodies(calls: { method: string; path: string; body: unknown }[]) {
  return calls.filter((c) => c.method === 'POST' && c.path.endsWith('/resolve')).map((c) => c.body);
}

function makeTidy(overrides: Partial<TidySession> = {}): TidySession {
  return {
    session_id: 's-1',
    entry_id: 'e-1',
    medium: 'game',
    title: 'Hades',
    release_year: 2020,
    status: 'finished',
    period_id: null,
    needs_period: true,
    unsplit: false,
    quality: null,
    enjoyment: null,
    ...overrides,
  };
}

describe('ImportReviewPage', () => {
  it('drops a row whose session was deleted elsewhere when its Save fails', async () => {
    let rows = [makeTidy({ needs_period: false, unsplit: true, quality: 3, enjoyment: 3 })];
    stubQueue([], {
      'GET /api/import-review/sessions': () => rows,
      'PATCH /api/sessions/*': () => {
        rows = [];
        return Response.json({ detail: 'session not found' }, { status: 404 });
      },
    });
    renderPage();

    const section = await screen.findByRole('region', { name: 'Sessions to tidy' });
    const hades = await within(section).findByRole('listitem', { name: 'Hades' });
    fireEvent.click(within(hades).getByRole('button', { name: 'Save' }));
    expect(await within(section).findByText('Every session is tidy.')).toBeInTheDocument();
  });

  it('gives a session its period and splits imported ratings', async () => {
    let rows = [
      makeTidy(),
      makeTidy({
        session_id: 's-2',
        title: 'Arrival',
        medium: 'film',
        needs_period: false,
        unsplit: true,
        quality: 4,
        enjoyment: 4,
      }),
    ];
    const { calls } = stubQueue([], {
      'GET /api/import-review/sessions': () => rows,
      'GET /api/periods': [{ id: 'p-1', name: 'Childhood', kind: 'bucket' }],
      'PATCH /api/sessions/*': (call: { path: string }) => {
        rows = rows.filter((row) => !call.path.endsWith(row.session_id));
        return {};
      },
    });
    renderPage();

    const section = await screen.findByRole('region', { name: 'Sessions to tidy' });
    const hades = await within(section).findByRole('listitem', { name: 'Hades' });
    const save = within(hades).getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled();
    await within(hades).findByRole('option', { name: 'Childhood' });
    fireEvent.change(within(hades).getByRole('combobox', { name: 'Period of Hades' }), {
      target: { value: 'p-1' },
    });
    fireEvent.click(save);
    await waitFor(() => {
      expect(within(section).queryByRole('listitem', { name: 'Hades' })).toBeNull();
    });

    const arrival = within(section).getByRole('listitem', { name: 'Arrival' });
    fireEvent.click(within(arrival).getByRole('button', { name: 'Enjoyment of Arrival 5' }));
    fireEvent.click(within(arrival).getByRole('button', { name: 'Save' }));
    expect(await within(section).findByText('Every session is tidy.')).toBeInTheDocument();
    expect(calls.filter((c) => c.method === 'PATCH').map((c) => c.body)).toEqual([
      { confirm_split: false, period_id: 'p-1' },
      { confirm_split: true, quality: 4, enjoyment: 5 },
    ]);
  });

  it('confirms the proposal, then the item leaves the list', async () => {
    const { calls } = stubQueue([makeItem(), makeItem({ id: 'r-3', title: 'Celeste' })]);
    renderPage();

    const card = await screen.findByRole('article', { name: 'Hades' });
    expect(screen.getByText('2 to review')).toBeInTheDocument();
    expect(within(card).getByText('Hades (2020)')).toBeInTheDocument();
    expect(within(card).getByText('steam · 90 % title match')).toBeInTheDocument();
    fireEvent.click(within(card).getByRole('button', { name: 'Confirm' }));

    await waitFor(() => {
      expect(screen.queryByRole('article', { name: 'Hades' })).toBeNull();
    });
    expect(screen.getByText('1 to review')).toBeInTheDocument();
    expect(resolveBodies(calls)).toEqual([{ action: 'confirm' }]);
  });

  it('makes the same-title library game the main choice for a Steam item', async () => {
    const steam = makeItem({
      importer: 'steam_owned',
      title: 'STAR WARS™ Knights of the Old Republic™',
      candidates: [
        { source: 'steam', title: 'STAR WARS™ Knights of the Old Republic™', kind: 'new entry' },
        { source: 'library', title: 'Star Wars: Knights of the Old Republic', year: 2003 },
      ],
    });
    const { calls } = stubQueue([steam]);
    renderPage();

    const card = await screen.findByRole('article', { name: steam.title });
    const keep = within(card).getByRole('button', { name: 'Keep as a separate game' });
    const pick = within(card).getByRole('button', { name: 'Pick' });
    expect(keep).not.toHaveClass('primary');
    expect(pick).toHaveClass('primary');
    fireEvent.click(pick);

    await waitFor(() => {
      expect(resolveBodies(calls)).toEqual([{ action: 'pick', candidate_index: 1 }]);
    });
  });

  it('remembers the medium filter after leaving the page', async () => {
    stubQueue([makeItem()]);
    renderPage();
    fireEvent.change(await screen.findByRole('combobox', { name: 'Show medium' }), {
      target: { value: 'film' },
    });
    cleanup();

    renderPage();
    expect(await screen.findByRole('combobox', { name: 'Show medium' })).toHaveValue('film');
    window.localStorage.clear();
  });

  it('shows one medium at a time when asked (round 4, S27.5)', async () => {
    stubQueue([
      makeItem(),
      makeItem({
        id: 'r-9',
        title: 'Arrival',
        payload: { work_id: 'w-9', title: 'Arrival', year: 2016, medium: 'film' },
      }),
    ]);
    renderPage();

    await screen.findByRole('article', { name: 'Hades' });
    expect(screen.getByText('2 to review')).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: 'Show medium' }), {
      target: { value: 'film' },
    });
    expect(screen.getByRole('article', { name: 'Arrival' })).toBeInTheDocument();
    expect(screen.queryByRole('article', { name: 'Hades' })).toBeNull();
    expect(screen.getByText('1 to review')).toBeInTheDocument();
    fireEvent.change(screen.getByRole('combobox', { name: 'Show medium' }), {
      target: { value: 'game' },
    });
    expect(screen.getByRole('article', { name: 'Hades' })).toBeInTheDocument();
    expect(screen.queryByRole('article', { name: 'Arrival' })).toBeNull();
  });

  it('picks another candidate, or keeps an item unmatched', async () => {
    const { calls } = stubQueue([makeItem(), makeItem({ id: 'r-3', title: 'Celeste' })]);
    renderPage();

    const hades = await screen.findByRole('article', { name: 'Hades' });
    fireEvent.click(within(hades).getByRole('button', { name: 'Pick' }));
    const celeste = screen.getByRole('article', { name: 'Celeste' });
    fireEvent.click(within(celeste).getByRole('button', { name: 'Keep unmatched' }));

    expect(await screen.findByText('Nothing to review.')).toBeInTheDocument();
    expect(calls.filter((c) => c.path.endsWith('/resolve')).map((c) => c.path)).toEqual([
      '/api/import-review/r-1/resolve',
      '/api/import-review/r-3/resolve',
    ]);
    expect(resolveBodies(calls)).toEqual([
      { action: 'pick', candidate_index: 1 },
      { action: 'keep_unmatched' },
    ]);
  });

  it('searches by hand and picks a hit as a new candidate', async () => {
    const { calls } = stubQueue([makeItem()], {
      'GET /api/search': searchOut([makeHit({ source_id: '999', title: 'Hades (2018)' })]),
    });
    renderPage();

    const card = await screen.findByRole('article', { name: 'Hades' });
    fireEvent.click(within(card).getByRole('button', { name: 'Search manually' }));
    expect(within(card).getByRole('searchbox', { name: 'Search for Hades' })).toHaveValue('Hades');
    const results = await within(card).findByRole('list', { name: 'Search results' });
    fireEvent.click(within(results).getByRole('button', { name: 'Use this' }));

    await screen.findByText('Nothing to review.');
    expect(resolveBodies(calls)).toEqual([
      {
        action: 'pick',
        candidate: expect.objectContaining({ source: 'steam', source_id: '999' }) as unknown,
      },
    ]);
  });

  it('picks which value fills each rating of a conflict', async () => {
    const { calls } = stubQueue([CONFLICT]);
    renderPage();

    const card = await screen.findByRole('article', { name: 'Celeste: rating' });
    expect(within(card).queryByRole('button', { name: 'Search manually' })).toBeNull();
    const apply = within(card).getByRole('button', { name: 'Apply' });
    const quality = within(card).getByRole('group', { name: 'Quality from' });
    fireEvent.click(within(quality).getByRole('radio', { name: 'spreadsheet: 8' }));
    expect(apply).toBeDisabled();
    const enjoyment = within(card).getByRole('group', { name: 'Enjoyment from' });
    fireEvent.click(within(enjoyment).getByRole('radio', { name: 'rawg: 9' }));
    fireEvent.click(apply);

    await screen.findByText('Nothing to review.');
    expect(resolveBodies(calls)).toEqual([
      { action: 'pick', fields: { quality: 0, enjoyment: 1 } },
    ]);
  });

  it('runs the enrichment and shows its summary', async () => {
    const { calls } = stubQueue([], {
      'POST /api/imports/enrichment': () => jobStarted('j-9'),
      'GET /api/jobs/*': makeJob({
        id: 'j-9',
        kind: 'import:enrichment',
        result: { updated: 2, skipped: 0, counts: { 'matched from review': 2 } },
      }),
      'GET /api/library': { groups: [] },
    });
    renderPage();

    fireEvent.click(await screen.findByRole('button', { name: 'Run enrichment now' }));

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Enrichment done: updated 2, skipped 0 · matched from review 2',
    );
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ medium: 'game' });
  });
});
