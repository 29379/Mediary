import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { jobStarted, makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import { PERIODS, PLATFORMS, makeEntry, makeHof } from './__fixtures__/entry.ts';
import { EntryPage } from './EntryPage.tsx';

async function renderDetails() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/entries/e-1']}>
        <Routes>
          <Route path="/entries/:entryId" element={<EntryPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole('tab', { name: 'Details' }));
  return {
    invalidated: () => invalidate.mock.calls.map(([filters]) => filters?.queryKey?.[0]),
  };
}

function stubApi(routes: Record<string, object> = {}) {
  return fakeApi({
    'GET /api/entries/e-1': makeEntry(),
    'GET /api/periods': PERIODS,
    'GET /api/platforms': PLATFORMS,
    'GET /api/hall-of-fame': makeHof(),
    'GET /api/works/id-sources': ['rawg', 'steam', 'wikidata'],
    ...routes,
  });
}

function writes(calls: readonly FakeCall[]) {
  return calls.filter((call) => call.method !== 'GET');
}

const EDITED = makeEntry({
  work: {
    ...makeEntry().work,
    original_title: 'Outer Wilds: Archaeologist Edition',
    length: 30,
    locks: { original_title: 'Outer Wilds', length: 22 },
  },
});

describe('Details tab: metadata control', () => {
  it('edits the fields, shows the locks and reverts one', async () => {
    const { calls } = stubApi({
      'PATCH /api/works/w-1': EDITED,
      'POST /api/works/w-1/revert': makeEntry(),
    });
    const { invalidated } = await renderDetails();

    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Original title' }), {
      target: { value: 'Outer Wilds: Archaeologist Edition' },
    });
    fireEvent.change(screen.getByRole('textbox', { name: /Length/ }), {
      target: { value: '30' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    const revert = await screen.findByRole('button', { name: 'Revert to fetched (22 hours)' });
    expect(screen.getAllByRole('img', { name: 'Locked: edited by hand' })).toHaveLength(2);
    expect(invalidated()).toEqual(
      expect.arrayContaining(['library', 'hall-of-fame', 'dashboards', 'import-review']),
    );

    fireEvent.click(revert);
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(2);
    });
    expect(writes(calls).map((call) => [call.method, call.path, call.body])).toEqual([
      [
        'PATCH',
        '/api/works/w-1',
        { original_title: 'Outer Wilds: Archaeologist Edition', length: 30 },
      ],
      ['POST', '/api/works/w-1/revert', { field: 'length' }],
    ]);
    await waitFor(() => {
      expect(screen.queryByRole('img', { name: 'Locked: edited by hand' })).toBeNull();
    });
  });

  it('refuses a blank title before sending', async () => {
    const { calls } = stubApi();
    await renderDetails();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Original title' }), {
      target: { value: ' ' },
    });
    expect(screen.getByRole('alert')).toHaveTextContent('The title cannot be empty.');
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled();
    expect(writes(calls)).toEqual([]);
  });

  it('shows the API message and a link when an ID belongs to another entry', async () => {
    const { calls } = stubApi({
      'PUT /api/works/w-1/external-ids': Response.json(
        {
          detail: {
            message: "steam:292030 already belongs to 'Skyrim'",
            entry_id: 'e-2',
            by_title: false,
          },
        },
        { status: 409 },
      ),
    });
    await renderDetails();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit IDs' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'steam ID' }), {
      target: { value: '292030' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save IDs' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/already belongs to 'Skyrim'/);
    expect(screen.getByRole('link', { name: 'Open that entry' })).toHaveAttribute(
      'href',
      '/entries/e-2',
    );
    expect(writes(calls)[0]?.body).toEqual({
      external_ids: { steam: '292030', rawg: 'outer-wilds' },
    });
  });

  it('adds and removes ID rows', async () => {
    const { calls } = stubApi({ 'PUT /api/works/w-1/external-ids': makeEntry() });
    await renderDetails();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit IDs' }));
    fireEvent.click(screen.getAllByRole('button', { name: 'Remove' })[1] as HTMLElement);
    fireEvent.click(screen.getByRole('button', { name: 'Add ID' }));
    await waitFor(() => {
      expect(screen.getAllByRole('option', { name: 'wikidata' }).length).toBeGreaterThan(0);
    });
    const sources = screen.getAllByRole('combobox', { name: 'ID source' });
    fireEvent.change(sources[1] as HTMLElement, { target: { value: 'wikidata' } });
    fireEvent.change(screen.getByRole('textbox', { name: 'wikidata ID' }), {
      target: { value: 'Q55614955' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Save IDs' }));

    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(writes(calls)[0]?.body).toEqual({
      external_ids: { steam: '753640', wikidata: 'Q55614955' },
    });
  });

  it('runs Enrich / refresh as a job and refreshes the entry when it ends', async () => {
    const { calls } = stubApi({
      'POST /api/entries/e-1/enrich': jobStarted('j-9'),
      'GET /api/jobs/j-9': makeJob({
        id: 'j-9',
        kind: 'enrich',
        result: {
          enrichment: { updated: 1, counts: { 'refreshed from sources': 1 } },
          cover: null,
        },
      }),
    });
    const { invalidated } = await renderDetails();

    fireEvent.click(await screen.findByRole('button', { name: 'Enrich / refresh' }));

    expect(await screen.findByText('Updated from the sources.')).toBeInTheDocument();
    expect(writes(calls).map((call) => call.path)).toEqual(['/api/entries/e-1/enrich']);
    expect(invalidated()).toEqual(
      expect.arrayContaining(['entry', 'library', 'dashboards', 'import-review', 'covers']),
    );
  });
});
