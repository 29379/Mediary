import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { makeEntry, makeHof, PERIODS, PLATFORMS } from '../entry/__fixtures__/entry.ts';
import { EntryPage } from '../entry/EntryPage.tsx';
import {
  ALPHA,
  BETA,
  DATASET_ID,
  EXPLORER,
  GAMMA,
  ITEMS,
  STATS,
  dataset,
} from './__fixtures__/sideDatasets.ts';
import { SideDatasetPage } from './SideDatasetPage.tsx';
import { SideDatasetsPage } from './SideDatasetsPage.tsx';

const BASE = `/api/side-datasets/${DATASET_ID}`;

function routes(extra: Record<string, object | ((call: FakeCall) => object)> = {}) {
  return {
    'GET /api/side-datasets': [
      { id: DATASET_ID, name: 'FromSoftware bosses', visibility: 'friends', subjects: 3, items: 8 },
    ],
    [`GET ${BASE}`]: dataset(),
    [`GET ${BASE}/stats`]: STATS,
    [`GET ${BASE}/explorer`]: EXPLORER,
    [`GET ${BASE}/items`]: ITEMS,
    'GET /api/library': { groups: [] },
    ...extra,
  };
}

function renderAt(path: string, extra: Parameters<typeof routes>[0] = {}) {
  const api = fakeApi(routes(extra));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/side-datasets" element={<SideDatasetsPage />} />
          <Route path="/side-datasets/:datasetId" element={<SideDatasetPage />} />
          <Route path="/entries/:entryId" element={<EntryPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return api;
}

const writes = (calls: readonly FakeCall[]) => calls.filter((call) => call.method !== 'GET');

describe('SideDatasetPage panel', () => {
  it('renders the checks, tables and all 14 charts from the stats', async () => {
    const api = renderAt(`/side-datasets/${DATASET_ID}?subject=${ALPHA}`);

    const checks = await screen.findByRole('region', { name: 'Quality checks' });
    expect(within(checks).getByText(/Not in the dictionary.*Secret/)).toBeTruthy();

    const statsTable = screen.getByRole('region', { name: 'Statistics' });
    const alphaRow = within(statsTable).getByRole('row', { name: /Alpha Souls/ });
    expect(alphaRow).toHaveAttribute('aria-current', 'true');
    expect(within(alphaRow).getByText(/≈ highest/)).toBeTruthy();
    expect(within(statsTable).getByRole('row', { name: /Beta Ring\*/ })).toBeTruthy();

    const questions = screen.getByRole('region', { name: 'Questions' });
    expect(within(questions).getAllByText(/within the margin: Beta Ring/)).toHaveLength(3);
    expect(within(questions).getByText('1 of 2 (clearly: 1)')).toBeTruthy();

    const charts = screen.getByRole('region', { name: 'Charts' });
    const titles = within(charts)
      .getAllByRole('heading', { level: 3 })
      .map((h) => h.textContent);
    expect(titles).toEqual([
      '1. Mean and median: Główni',
      '2. Mean and median: Opcjonalni',
      '3. Mean and median: All',
      '4. Rating distribution: Główni',
      '5. Rating distribution: Opcjonalni',
      '6. Rating distribution: All',
      '7. Standard deviation',
      '8. Główni − Opcjonalni',
      '9. DLC − Podstawka',
      '10. Progression: Główni',
      '11. Progression: Opcjonalni',
      '12. Progression: All',
      '13. Trend slope',
    ]);
    expect(within(charts).getAllByRole('img')).toHaveLength(13);

    const explorer = screen.getByRole('region', { name: '14. Explorer' });
    expect(
      await within(explorer).findByRole('img', { name: /Alpha Souls in play order/ }),
    ).toBeTruthy();
    expect(within(explorer).getByRole('cell', { name: 'Twin Wardens' })).toBeTruthy();
    const explorerCall = api.calls.find((c) => c.path === `${BASE}/explorer`);
    expect(explorerCall?.search).toBe(`?subject=${ALPHA}&perspective=all`);
  });

  it('#explorer scrolls to the explorer once it has drawn (S21.2)', async () => {
    const scrolled: Element[] = [];
    const original = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = function scrollIntoView(this: Element) {
      scrolled.push(this);
    };
    try {
      renderAt(`/side-datasets/${DATASET_ID}?subject=${ALPHA}#explorer`);
      const explorer = await screen.findByRole('region', { name: '14. Explorer' });
      await within(explorer).findByRole('img', { name: /Alpha Souls in play order/ });
      await waitFor(() => {
        expect(scrolled).toEqual([explorer]);
      });
    } finally {
      Element.prototype.scrollIntoView = original;
    }
  });

  it('switches the explorer perspective through the URL', async () => {
    const api = renderAt(`/side-datasets/${DATASET_ID}`);
    const explorer = await screen.findByRole('region', { name: '14. Explorer' });
    fireEvent.change(within(explorer).getByLabelText('Perspective'), {
      target: { value: 'group:Główni' },
    });
    await waitFor(() => {
      expect(
        api.calls.some(
          (c) => c.search === `?subject=${ALPHA}&perspective=group%3AG%C5%82%C3%B3wni`,
        ),
      ).toBe(true);
    });
  });
});

describe('SideDatasetPage data editor', () => {
  it('sends the new play order when an item moves', async () => {
    let stored = ITEMS;
    const api = renderAt(`/side-datasets/${DATASET_ID}?tab=data`, {
      [`GET ${BASE}/items`]: () => stored,
      [`PUT ${BASE}/subjects/*/order`]: (call: FakeCall) => {
        const ids = (call.body as { item_ids: string[] }).item_ids;
        stored = ids.flatMap((id, i) => {
          const found = ITEMS.find((it) => it.id === id);
          return found ? [{ ...found, play_order: i }] : [];
        });
        return stored;
      },
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Move Gatekeeper down' }));
    await waitFor(() => {
      expect(writes(api.calls)).toHaveLength(1);
    });
    const call = writes(api.calls)[0];
    expect(call?.method).toBe('PUT');
    expect(call?.path).toBe(`${BASE}/subjects/${ALPHA}/order`);
    expect(call?.body).toEqual({ item_ids: ['i-2', 'i-1', 'i-3', 'i-4'] });
    const list = screen.getByRole('region', { name: 'Items of Alpha Souls' });
    const names = within(list)
      .getAllByRole('listitem')
      .map((li) => li.querySelector('.side-item-name')?.textContent);
    expect(names).toEqual(['Twin Wardens', 'Gatekeeper', 'Hidden Wyrm', 'Final Lord']);
  });

  it('moves the selected subject down', async () => {
    const api = renderAt(`/side-datasets/${DATASET_ID}?tab=data`, {
      [`PUT ${BASE}/subjects/order`]: [],
    });
    expect(
      await screen.findByRole('button', { name: 'Move subject Alpha Souls up' }),
    ).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Move subject Alpha Souls down' }));
    await waitFor(() => {
      expect(writes(api.calls)).toEqual([
        expect.objectContaining({
          method: 'PUT',
          path: `${BASE}/subjects/order`,
          body: { subject_ids: [BETA, ALPHA, GAMMA] },
        }),
      ]);
    });
  });

  it('shows item images and uploads, replaces or removes one while editing', async () => {
    const uploaded = '/api/side-datasets/images/' + 'a'.repeat(64) + '.png';
    const [first, second, ...rest] = ITEMS;
    const items = [
      { ...first, image_path: `upload:${'a'.repeat(64)}.png`, image_url: uploaded },
      { ...second, image_path: 'img/b1.png' },
      ...rest,
    ];
    const api = renderAt(`/side-datasets/${DATASET_ID}?tab=data`, {
      [`GET ${BASE}/items`]: items,
      [`POST ${BASE}/items/*/image`]: items[1] ?? {},
      [`DELETE ${BASE}/items/*/image`]: items[0] ?? {},
    });
    expect(await screen.findByRole('img', { name: 'Image of Gatekeeper' })).toHaveAttribute(
      'src',
      uploaded,
    );
    expect(screen.queryByText(/Sheet image/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Upload an image/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Edit Twin Wardens' }));
    expect(screen.getByText('Sheet image: img/b1.png')).toBeInTheDocument();
    const file = new File([new Uint8Array([137, 80, 78, 71])], 'boss.png', { type: 'image/png' });
    fireEvent.change(screen.getByLabelText('Upload an image of Twin Wardens'), {
      target: { files: [file] },
    });
    await waitFor(() => {
      expect(writes(api.calls)).toHaveLength(1);
    });
    expect(writes(api.calls)[0]).toMatchObject({
      method: 'POST',
      path: `${BASE}/items/i-2/image`,
    });

    fireEvent.click(screen.getByRole('button', { name: 'Edit Gatekeeper' }));
    fireEvent.click(screen.getByRole('button', { name: 'Remove the image of Gatekeeper' }));
    await waitFor(() => {
      expect(writes(api.calls)).toHaveLength(2);
    });
    expect(writes(api.calls)[1]).toMatchObject({
      method: 'DELETE',
      path: `${BASE}/items/i-1/image`,
    });
  });

  it('adds an item, saves the dictionary and the parameters', async () => {
    const api = renderAt(`/side-datasets/${DATASET_ID}?tab=data`, {
      [`POST ${BASE}/subjects/*/items`]: ITEMS[0] ?? {},
      [`PUT ${BASE}/dictionary`]: dataset(),
      [`PUT ${BASE}/parameters`]: dataset(),
    });
    const add = await screen.findByRole('form', { name: 'Add an item' });
    fireEvent.change(within(add).getByLabelText('Name'), { target: { value: 'New Boss' } });
    fireEvent.change(within(add).getByLabelText('Rating'), { target: { value: '5' } });
    fireEvent.click(within(add).getByRole('button', { name: 'Add item' }));

    const dictionary = screen.getByRole('region', { name: 'Dictionary' });
    fireEvent.change(within(dictionary).getByLabelText('Row 2 group'), {
      target: { value: 'Side' },
    });
    fireEvent.click(within(dictionary).getByRole('button', { name: 'Save dictionary' }));

    const parameters = screen.getByRole('region', { name: 'Parameters' });
    fireEvent.change(within(parameters).getByLabelText('Small sample below n'), {
      target: { value: '8' },
    });
    fireEvent.click(within(parameters).getByRole('button', { name: 'Save parameters' }));

    await waitFor(() => {
      expect(writes(api.calls)).toHaveLength(3);
    });
    const [post, dict, params] = writes(api.calls);
    expect(post?.body).toEqual({ name: 'New Boss', category: 'Main', rating: 5, note: null });
    expect(dict?.body).toEqual([
      { category: 'Main', group: 'Główni', source: 'Podstawka' },
      { category: 'Optional', group: 'Side', source: 'Podstawka' },
    ]);
    expect(params?.body).toMatchObject({ small_sample_n: 8, window_half_width: 0.15 });
  });

  it('says whether the parameters are saved, next to the button (S20.3)', async () => {
    let saved = dataset();
    renderAt(`/side-datasets/${DATASET_ID}?tab=data`, {
      [`GET ${BASE}`]: () => saved,
      [`PUT ${BASE}/parameters`]: () => {
        saved = { ...saved, parameters: { ...saved.parameters, small_sample_n: 8 } };
        return saved;
      },
    });
    const parameters = await screen.findByRole('region', { name: 'Parameters' });
    fireEvent.change(within(parameters).getByLabelText('Small sample below n'), {
      target: { value: '8' },
    });
    expect(within(parameters).getByRole('status')).toHaveTextContent('Unsaved changes');

    fireEvent.click(within(parameters).getByRole('button', { name: 'Save parameters' }));
    await waitFor(() => {
      expect(
        within(screen.getByRole('region', { name: 'Parameters' })).getByRole('status'),
      ).toHaveTextContent('Saved. The panel now uses n = 8.');
    });
  });

  it('re-imports and applies only the confirmed changes', async () => {
    const changes = [
      {
        item_id: 'i-1',
        subject: 'Alpha Souls',
        item: 'Gatekeeper',
        field: 'rating',
        old: 3,
        new: 4,
      },
      {
        item_id: 'i-2',
        subject: 'Alpha Souls',
        item: 'Twin Wardens',
        field: 'category',
        old: 'Main',
        new: 'Optional',
      },
    ];
    const api = renderAt(`/side-datasets/${DATASET_ID}?tab=data`, {
      'POST /api/imports/side-dataset': { job_id: 'j-1' },
      'GET /api/jobs/j-1': {
        id: 'j-1',
        kind: 'import',
        status: 'succeeded',
        progress: 1,
        message: null,
        result: {
          report: { read: 266, created: 0, skipped: 264, warnings: [] },
          dataset_id: DATASET_ID,
          first_import: false,
          changes,
        },
        created_at: '2026-12-18T10:00:00',
        updated_at: '2026-12-18T10:00:01',
      },
      [`POST ${BASE}/import-changes`]: { applied: 1 },
    });
    const panel = await screen.findByRole('region', { name: 'Re-import' });
    fireEvent.change(within(panel).getByLabelText('File'), {
      target: { value: 'C:\\bosses.xlsx' },
    });
    fireEvent.click(within(panel).getByRole('button', { name: 'Import' }));

    const form = await screen.findByRole('form', { name: 'Changes to confirm' });
    expect(within(panel).getByText(/read 266, created 0, unchanged 264/)).toBeTruthy();
    fireEvent.click(within(form).getByLabelText('Take category of Twin Wardens'));
    fireEvent.click(within(form).getByRole('button', { name: 'Apply 1 changes' }));

    expect(await screen.findByText('Applied 1 changes.')).toBeTruthy();
    const [start, apply] = writes(api.calls);
    expect(start?.body).toEqual({ path: 'C:\\bosses.xlsx', dry_run: false });
    expect(apply?.body).toEqual({ changes: [changes[0]] });
  });
});

describe('side datasets list and entry card', () => {
  it('lists the datasets', async () => {
    renderAt('/side-datasets');
    expect(await screen.findByRole('link', { name: 'FromSoftware bosses' })).toHaveAttribute(
      'href',
      `/side-datasets/${DATASET_ID}`,
    );
  });

  it('shows the summary card on a linked entry', async () => {
    const linked = dataset({
      subjects: [
        {
          id: ALPHA,
          label: 'Alpha Souls',
          short_label: 'AS',
          position: 0,
          entry_id: 'e-1',
          items: 4,
        },
      ],
    });
    renderAt('/entries/e-1', {
      'GET /api/entries/e-1': makeEntry(),
      'GET /api/periods': PERIODS,
      'GET /api/platforms': PLATFORMS,
      'GET /api/hall-of-fame': makeHof(),
      [`GET ${BASE}`]: linked,
    });
    fireEvent.click(await screen.findByRole('tab', { name: 'Side datasets' }));
    const card = await screen.findByRole('region', { name: 'FromSoftware bosses: Alpha Souls' });
    expect(await within(card).findByText('Twin Wardens')).toBeTruthy();
    expect(within(card).getByText('3.67 / 6')).toBeTruthy();
    expect(within(card).getByText('Final Lord')).toBeTruthy();
    expect(within(card).getByRole('link', { name: /Open in the panel/ })).toHaveAttribute(
      'href',
      `/side-datasets/${DATASET_ID}?subject=${ALPHA}#explorer`,
    );
  });
});
