import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { jobStarted, makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import {
  LIST_ID,
  NOITA,
  OUTER,
  placed,
  ranking,
  SEKIRO,
  TIER_A,
  TIER_S,
  tierList,
  TRAY_TILES,
} from './__fixtures__/tierLists.ts';
import { TierListPage } from './TierListPage.tsx';
import { TierListsPage } from './TierListsPage.tsx';

const BASE = `/api/tier-lists/${LIST_ID}`;

type Routes = Record<string, object | ((call: FakeCall) => object)>;

function renderAt(path: string, extra: Routes = {}) {
  const api = fakeApi({
    'GET /api/tier-lists': [
      { id: LIST_ID, name: 'Best of 2019', medium: 'game', kind: 'tier_list', placed: 3 },
    ],
    [`GET ${BASE}`]: tierList(),
    [`GET ${BASE}/candidates`]: TRAY_TILES,
    'GET /api/periods': [
      { id: 'p-2025', name: '2025', kind: 'year', start_date: null, end_date: null },
    ],
    ...extra,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/tier-lists" element={<TierListsPage />} />
          <Route path="/tier-lists/:listId" element={<TierListPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return api;
}

const writes = (calls: readonly FakeCall[]) => calls.filter((call) => call.method !== 'GET');

function tileTitles(region: HTMLElement): string[] {
  return within(region)
    .queryAllByRole('img')
    .map((img) => img.getAttribute('alt') ?? '');
}

describe('TierListsPage', () => {
  it('lists the tier lists and creates one with a scope', async () => {
    const api = renderAt('/tier-lists', {
      'POST /api/tier-lists': { ...tierList(), id: 'new-list', name: 'Finished 2025' },
      'GET /api/tier-lists/new-list': { ...tierList(), id: 'new-list', name: 'Finished 2025' },
      'GET /api/tier-lists/new-list/candidates': [],
    });
    expect(await screen.findByRole('link', { name: 'Best of 2019' })).toHaveAttribute(
      'href',
      `/tier-lists/${LIST_ID}`,
    );
    expect(screen.getByText(/Tier list · game · 3 placed/)).toBeTruthy();

    const form = screen.getByRole('form', { name: 'New tier list' });
    fireEvent.change(within(form).getByLabelText('Name'), { target: { value: ' Finished 2025 ' } });
    fireEvent.change(within(form).getByLabelText('Kind'), { target: { value: 'ranking' } });
    fireEvent.click(within(form).getByLabelText('Finished'));
    await within(form).findByRole('option', { name: '2025' });
    fireEvent.change(within(form).getByLabelText('Period'), { target: { value: 'p-2025' } });
    fireEvent.change(within(form).getByLabelText('Released from'), { target: { value: '2010' } });
    fireEvent.click(within(form).getByRole('button', { name: 'Create' }));

    expect(await screen.findByRole('heading', { name: 'Finished 2025' })).toBeTruthy();
    expect(writes(api.calls)).toEqual([
      {
        method: 'POST',
        path: '/api/tier-lists',
        search: '',
        body: {
          name: 'Finished 2025',
          kind: 'ranking',
          medium: 'game',
          scope: {
            statuses: ['finished'],
            period_id: 'p-2025',
            release_year_from: 2010,
            release_year_to: null,
          },
        },
      },
    ]);
  });

  it('deletes a list from the overview after confirming', async () => {
    const confirm = vi
      .spyOn(window, 'confirm')
      .mockReturnValueOnce(false)
      .mockReturnValueOnce(true);
    const api = renderAt('/tier-lists', {
      [`DELETE ${BASE}`]: new Response(null, { status: 204 }),
    });
    const button = await screen.findByRole('button', { name: 'Delete Best of 2019' });
    fireEvent.click(button);
    expect(writes(api.calls)).toEqual([]);
    fireEvent.click(button);
    await waitFor(() => {
      expect(writes(api.calls)).toEqual([
        expect.objectContaining({ method: 'DELETE', path: BASE }),
      ]);
    });
    expect(confirm).toHaveBeenLastCalledWith(expect.stringContaining('Best of 2019'));
    confirm.mockRestore();
  });

  it('refuses a reversed release-year range', async () => {
    const api = renderAt('/tier-lists');
    const form = await screen.findByRole('form', { name: 'New tier list' });
    fireEvent.change(within(form).getByLabelText('Name'), { target: { value: 'X' } });
    fireEvent.change(within(form).getByLabelText('Released from'), { target: { value: '2020' } });
    fireEvent.change(within(form).getByLabelText('to'), { target: { value: '2001' } });
    fireEvent.click(within(form).getByRole('button', { name: 'Create' }));
    expect(await within(form).findByRole('alert')).toHaveTextContent(/after the last/);
    expect(writes(api.calls)).toEqual([]);
  });
});

describe('TierListPage editor', () => {
  it('renames the list', async () => {
    const api = renderAt(`/tier-lists/${LIST_ID}`, {
      [`PATCH ${BASE}`]: { ...tierList(), name: 'Best of the decade' },
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Rename' }));
    const field = screen.getByRole('textbox', { name: 'Tier list name' });
    fireEvent.change(field, { target: { value: ' Best of the decade ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));

    expect(await screen.findByRole('heading', { name: 'Best of the decade' })).toBeTruthy();
    expect(writes(api.calls)).toEqual([
      expect.objectContaining({
        method: 'PATCH',
        path: BASE,
        body: { name: 'Best of the decade' },
      }),
    ]);
  });

  it('deletes the list after confirming and goes back to the overview', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const api = renderAt(`/tier-lists/${LIST_ID}`, {
      [`DELETE ${BASE}`]: new Response(null, { status: 204 }),
    });
    await screen.findByRole('region', { name: 'Tier S' });
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }));

    expect(await screen.findByRole('form', { name: 'New tier list' })).toBeTruthy();
    expect(writes(api.calls)).toEqual([expect.objectContaining({ method: 'DELETE', path: BASE })]);
    confirm.mockRestore();
  });

  it('shows the tiers, their tiles and the tray', async () => {
    renderAt(`/tier-lists/${LIST_ID}`);
    const s = await screen.findByRole('region', { name: 'Tier S' });
    expect(tileTitles(s)).toEqual(['Outer Wilds (2019)', 'Sekiro (2019)']);
    expect(tileTitles(screen.getByRole('region', { name: 'Tier A' }))).toEqual(['Noita (2020)']);
    expect(
      within(screen.getByRole('region', { name: 'Tier B' })).getByText('Drop here'),
    ).toBeTruthy();
    const tray = screen.getByRole('region', { name: 'Tray' });
    expect(await within(tray).findByRole('img', { name: 'Celeste (2018)' })).toBeTruthy();
    expect(tileTitles(tray)).toEqual(['Celeste (2018)', 'Hades (2020)']);
    expect(within(s).getByRole('button', { name: 'Drag Sekiro' })).toBeTruthy();
  });

  it('sends a tile back to the tray at once, then saves it', async () => {
    let stored = tierList();
    const api = renderAt(`/tier-lists/${LIST_ID}`, {
      [`GET ${BASE}`]: () => stored,
      [`DELETE ${BASE}/placements/*`]: () => {
        stored = tierList({ placements: [placed(OUTER, TIER_S, 0), placed(NOITA, TIER_A, 0)] });
        return stored;
      },
      [`GET ${BASE}/candidates`]: () =>
        stored.placements.length === 3 ? TRAY_TILES : [...TRAY_TILES, SEKIRO],
    });
    const s = await screen.findByRole('region', { name: 'Tier S' });
    fireEvent.click(within(s).getByRole('button', { name: 'Back to the tray: Sekiro' }));
    await waitFor(() => {
      expect(tileTitles(s)).toEqual(['Outer Wilds (2019)']);
    });
    const tray = screen.getByRole('region', { name: 'Tray' });
    await waitFor(() => {
      expect(tileTitles(tray)).toContain('Sekiro (2019)');
    });
    expect(writes(api.calls).map((c) => `${c.method} ${c.path}`)).toEqual([
      `DELETE ${BASE}/placements/${SEKIRO.entry_id}`,
    ]);
  });

  it('edits, adds, moves and deletes tiers', async () => {
    const api = renderAt(`/tier-lists/${LIST_ID}`, {
      [`PATCH ${BASE}/tiers/*`]: () =>
        tierList({
          tiers: tierList().tiers.map((t) => (t.id === TIER_S ? { ...t, label: 'S+' } : t)),
        }),
      [`POST ${BASE}/tiers`]: tierList(),
      [`PUT ${BASE}/tiers/order`]: tierList(),
      [`DELETE ${BASE}/tiers/*`]: tierList(),
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Edit tiers' }));
    const editor = screen.getByRole('region', { name: 'Edit tiers' });

    const rowS = within(editor).getByRole('form', { name: 'Tier S' });
    expect(within(rowS).getByRole('button', { name: 'Save' })).toBeDisabled();
    fireEvent.change(within(rowS).getByLabelText('Tier S label'), { target: { value: 'S+' } });
    fireEvent.click(within(rowS).getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('region', { name: 'Tier S+' })).toBeTruthy();

    const add = within(editor).getByRole('form', { name: 'Add a tier' });
    fireEvent.change(within(add).getByLabelText('New tier label'), { target: { value: 'Z' } });
    fireEvent.change(within(add).getByLabelText('New tier colour'), {
      target: { value: '#123456' },
    });
    fireEvent.click(within(add).getByRole('button', { name: 'Add tier' }));
    await waitFor(() => {
      expect(api.calls.some((c) => c.method === 'POST')).toBe(true);
    });

    fireEvent.click(within(editor).getByRole('button', { name: 'Move tier A down' }));
    await waitFor(() => {
      expect(api.calls.some((c) => c.method === 'PUT')).toBe(true);
    });
    fireEvent.click(within(editor).getByRole('button', { name: 'Delete tier A' }));
    await waitFor(() => {
      expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true);
    });

    expect(writes(api.calls).map((c) => [c.method, c.path, c.body])).toEqual([
      ['PATCH', `${BASE}/tiers/${TIER_S}`, { label: 'S+' }],
      ['POST', `${BASE}/tiers`, { label: 'Z', colour: '#123456' }],
      ['PUT', `${BASE}/tiers/order`, { tier_ids: [TIER_S, tierList().tiers[2]?.id, TIER_A] }],
      ['DELETE', `${BASE}/tiers/${TIER_A}`, undefined],
    ]);
  });

  it('saves a new scope', async () => {
    const api = renderAt(`/tier-lists/${LIST_ID}`, {
      [`PATCH ${BASE}`]: tierList({ scope: { statuses: [], release_year_from: 2015 } }),
    });
    await screen.findByRole('region', { name: 'Tier S' });
    fireEvent.click(screen.getByText('Scope'));
    fireEvent.click(screen.getByLabelText('Finished'));
    fireEvent.click(screen.getByRole('button', { name: 'Save scope' }));
    await waitFor(() => {
      expect(writes(api.calls)).toHaveLength(1);
    });
    expect(writes(api.calls)[0]?.body).toEqual({
      scope: { statuses: [], period_id: null, release_year_from: 2015, release_year_to: null },
    });
  });

  it('shows a RANKING as one numbered row without tier editing', async () => {
    renderAt(`/tier-lists/${LIST_ID}`, { [`GET ${BASE}`]: ranking() });
    const row = await screen.findByRole('region', { name: 'Ranking' });
    expect(tileTitles(row)).toEqual(['Sekiro (2019)', 'Outer Wilds (2019)']);
    expect(within(row).getByText('1')).toBeTruthy();
    expect(within(row).getByText('2')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Edit tiers' })).toBeNull();
    expect(screen.getByText(/Ranking · game · 2 placed/)).toBeTruthy();
  });

  it('exports a PNG and links the file', async () => {
    const api = renderAt(`/tier-lists/${LIST_ID}`, {
      [`POST ${BASE}/export`]: () => jobStarted('j-png'),
      'GET /api/jobs/*': makeJob({
        id: 'j-png',
        kind: 'tierlist:export',
        result: {
          name: 'tierlist-best-of-2019-20261218-120000.png',
          size: 1234,
          url: '/api/tier-lists/exports/tierlist-best-of-2019-20261218-120000.png',
        },
      }),
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Export PNG' }));
    const link = await screen.findByRole('link', { name: /Download tierlist-best-of-2019/ });
    expect(link).toHaveAttribute(
      'href',
      '/api/tier-lists/exports/tierlist-best-of-2019-20261218-120000.png',
    );
    expect(api.calls.some((c) => c.method === 'POST' && c.path === `${BASE}/export`)).toBe(true);
  });
});
