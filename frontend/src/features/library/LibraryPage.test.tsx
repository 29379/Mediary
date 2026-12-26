import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { jobStarted, makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import {
  LIBRARY,
  OTHER_POLICY,
  POLICY,
  VIEW,
  libraryItem,
  openAllGroups,
} from './__fixtures__/library.ts';
import { LibraryPage } from './LibraryPage.tsx';

function Location() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname + location.search}</output>;
}

function renderPage(path = '/library/game') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route
            path="/library/:medium"
            element={
              <>
                <LibraryPage />
                <Location />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const SILENT_HILL = libraryItem('Silent Hill');
const MYSTERY = libraryItem('Mystery Game');

function stubApi(extra: Record<string, object | ((call: FakeCall) => object)> = {}) {
  return fakeApi({
    'GET /api/library': (call: FakeCall) => ({
      ...LIBRARY,
      policy_name: call.search.includes('policy=p-short') ? 'Shortest first' : 'Spreadsheet order',
    }),
    'GET /api/views': [VIEW],
    'GET /api/sort-policies': [POLICY, OTHER_POLICY],
    'GET /api/sort-policies/defaults': { all: POLICY.id, game: POLICY.id },
    'GET /api/entries/*': {
      sessions: [
        { id: 's-old', sequence: 0 },
        { id: 's-new', sequence: 1 },
      ],
    },
    'PATCH /api/entries/*': {},
    'PATCH /api/sessions/*': {},
    'PUT /api/entries/*/pin': {},
    'POST /api/views': (call: FakeCall) => ({ ...(call.body as object), id: 'v-new' }),
    'PUT /api/views/*': VIEW,
    'PATCH /api/sort-policies/*': POLICY,
    'PUT /api/sort-policies/defaults/*': {},
    ...extra,
  });
}

function writes(calls: readonly FakeCall[]) {
  return calls.filter((call) => call.method !== 'GET');
}

function libraryLoads(calls: readonly FakeCall[]) {
  return calls.filter((call) => call.method === 'GET' && call.path === '/api/library').length;
}

function headers() {
  return screen
    .getAllByRole('columnheader')
    .map((th) => th.textContent)
    .filter((text) => text !== 'Cover' && text !== 'Reorder' && text !== 'Select');
}

describe('LibraryPage', () => {
  beforeEach(() => {
    openAllGroups();
  });

  it('searches titles: collapsed groups with matches open, others hide', async () => {
    stubViewport(1280);
    window.localStorage.clear(); // the default: everything collapsed but In progress
    stubApi();
    renderPage();
    await screen.findByText(/sorted by/);
    expect(screen.queryByText('Silent Hill')).not.toBeInTheDocument();

    const search = screen.getByRole('searchbox', { name: 'Search the library' });
    fireEvent.change(search, { target: { value: 'cicha' } });
    expect(screen.getByText('Silent Hill')).toBeInTheDocument();
    expect(screen.queryByText('Mystery Game')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /All-time/ })).not.toBeInTheDocument();

    fireEvent.change(search, { target: { value: 'zzz' } });
    expect(screen.getByText(/No titles match/)).toBeInTheDocument();

    fireEvent.change(search, { target: { value: '' } });
    expect(screen.queryByText('Silent Hill')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Backlog/ })).toHaveAttribute(
      'aria-expanded',
      'false',
    );
  });

  it('filters by one PERIOD, remembered across MEDIUMS (ADR-0022)', async () => {
    stubViewport(1280);
    const periods = [
      { id: 'p-2022', name: '2022', kind: 'year', start_date: '2022-01-01', end_date: null },
      { id: 'p-2023', name: '2023', kind: 'year', start_date: '2023-01-01', end_date: null },
    ];
    const { calls } = stubApi({ 'GET /api/periods': periods });
    renderPage();
    await screen.findByText(/sorted by/);
    const select = screen.getByRole('combobox', { name: 'Period' });
    expect(select).toHaveValue('');
    expect(
      within(select)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['All periods', '2023', '2022']);

    fireEvent.change(select, { target: { value: 'p-2023' } });
    expect(await screen.findByText(/2023 and the Backlog/)).toBeInTheDocument();
    expect(window.localStorage.getItem('mediary.library.period')).toBe('p-2023');
    expect(calls.at(-1)?.search).toContain('period=p-2023');

    fireEvent.click(screen.getByRole('link', { name: 'Movies' }));
    await waitFor(() => {
      expect(screen.getByTestId('location')).toHaveTextContent('/library/film');
    });
    await waitFor(() => {
      const last = calls.filter((c) => c.path === '/api/library').at(-1);
      expect(last?.search).toBe('?medium=film&period=p-2023');
    });
    expect(screen.getByRole('combobox', { name: 'Period' })).toHaveValue('p-2023');
  });

  it('falls back to All periods when the remembered PERIOD is gone', async () => {
    stubViewport(1280);
    window.localStorage.setItem('mediary.library.period', 'p-pruned');
    const { calls } = stubApi({ 'GET /api/periods': [] });
    renderPage();
    await screen.findByText(/sorted by/);
    const loads = calls.filter((c) => c.path === '/api/library');
    expect(loads.map((c) => c.search)).toEqual(['?medium=game']);
    expect(window.localStorage.getItem('mediary.library.period')).toBeNull();
  });

  it('loads the library for the medium and remembers the layout', async () => {
    stubViewport(1280);
    const { fetchMock } = stubApi();
    renderPage();

    expect(await screen.findByText('4 games · sorted by Spreadsheet order')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/library?medium=game', expect.anything());
    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Games' })).toHaveClass('active');
    expect(screen.getByRole('link', { name: 'Movies' })).toHaveAttribute('href', '/library/film');
    expect(screen.getByText('All')).toHaveAttribute('aria-disabled', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Grid' }));
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(window.localStorage.getItem('mediary.library.layout')).toBe('grid');
  });

  it('shows the API error', async () => {
    stubViewport(1280);
    stubApi({ 'GET /api/library': Response.json({ detail: 'unknown view' }, { status: 404 }) });
    renderPage();

    expect(await screen.findByRole('alert')).toHaveTextContent('unknown view');
  });

  it('switches to a saved view: its columns and policy', async () => {
    stubViewport(1280);
    const { calls } = stubApi();
    renderPage();
    await screen.findByText(/sorted by Spreadsheet order/);

    fireEvent.change(await screen.findByRole('combobox', { name: 'View' }), {
      target: { value: VIEW.id },
    });

    expect(await screen.findByText(/sorted by Shortest first/)).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/library/game?view=v-short');
    expect(calls.some((c) => c.search === '?medium=game&view=v-short&policy=p-short')).toBe(true);
    expect(headers()).toEqual(['Title', 'Score']);
  });

  it('renames the selected view without its unsaved changes, then deletes it', async () => {
    stubViewport(1280);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const { calls } = stubApi({ 'DELETE /api/views/*': new Response(null, { status: 204 }) });
    renderPage(`/library/game?view=${VIEW.id}`);
    await screen.findByText(/sorted by Shortest first/);

    fireEvent.click(screen.getByRole('button', { name: 'Columns' }));
    fireEvent.click(
      within(screen.getByRole('dialog', { name: 'Columns' })).getByRole('checkbox', {
        name: 'Platform',
      }),
    );
    fireEvent.click(screen.getByRole('button', { name: 'Rename' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'View name' }), {
      target: { value: 'Quick ones' },
    });
    fireEvent.click(
      within(screen.getByRole('form', { name: 'Rename view name' })).getByRole('button', {
        name: 'Save',
      }),
    );
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(writes(calls)[0]).toMatchObject({
      method: 'PUT',
      path: `/api/views/${VIEW.id}`,
      body: {
        name: 'Quick ones',
        medium: VIEW.medium,
        layout: VIEW.layout,
        columns: VIEW.columns,
        filters: VIEW.filters,
        policy_id: VIEW.policy_id,
      },
    });

    fireEvent.click(screen.getByRole('button', { name: 'Delete view' }));
    await waitFor(() => {
      expect(screen.getByTestId('location')).toHaveTextContent(/^\/library\/game$/);
    });
    expect(writes(calls)[1]).toMatchObject({ method: 'DELETE', path: `/api/views/${VIEW.id}` });
    confirm.mockRestore();
  });

  it('picks columns and saves them as a new view', async () => {
    stubViewport(1280);
    const { calls } = stubApi();
    renderPage();
    await screen.findByText(/sorted by/);

    fireEvent.click(screen.getByRole('button', { name: 'Columns' }));
    const picker = screen.getByRole('dialog', { name: 'Columns' });
    expect(within(picker).getByRole('checkbox', { name: 'Title' })).toBeDisabled();
    fireEvent.click(within(picker).getByRole('checkbox', { name: 'Platform' }));
    fireEvent.click(within(picker).getByRole('button', { name: 'Move Score up' }));

    expect(headers()).toEqual([
      'Title',
      'Year',
      'Length',
      'Score',
      'Priority',
      'Status',
      'Quality',
      'Enjoyment',
      'HoF',
      'Note',
    ]);
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Save as…' }));
    const form = screen.getByRole('form', { name: 'Save view as' });
    fireEvent.change(within(form).getByLabelText('View name'), { target: { value: 'Lean' } });
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }));

    await waitFor(() => {
      expect(screen.getByTestId('location')).toHaveTextContent('?view=v-new');
    });
    expect(writes(calls)).toEqual([
      expect.objectContaining({
        method: 'POST',
        path: '/api/views',
        body: {
          name: 'Lean',
          medium: 'game',
          layout: 'table',
          columns: [
            'title',
            'year',
            'length',
            'score',
            'priority',
            'status',
            'quality',
            'enjoyment',
            'hof',
            'note',
          ],
          filters: {},
          policy_id: null,
        },
      }),
    ]);
  });

  it('edits priority and status inline, then refetches', async () => {
    stubViewport(1280);
    const { calls } = stubApi();
    renderPage();
    await screen.findByText(/sorted by/);
    const loads = libraryLoads(calls);

    fireEvent.change(screen.getByRole('combobox', { name: 'Priority of Silent Hill' }), {
      target: { value: '5' },
    });
    await waitFor(() => {
      expect(libraryLoads(calls)).toBe(loads + 1);
    });
    fireEvent.change(screen.getByRole('combobox', { name: 'Status of Silent Hill' }), {
      target: { value: 'finished' },
    });
    await waitFor(() => {
      expect(libraryLoads(calls)).toBe(loads + 2);
    });

    expect(writes(calls)).toEqual([
      expect.objectContaining({
        method: 'PATCH',
        path: `/api/entries/${SILENT_HILL.entry_id}`,
        body: { priority: 5 },
      }),
      expect.objectContaining({
        method: 'PATCH',
        path: `/api/sessions/${SILENT_HILL.session_id}`, // the row's own session (ADR-0027)
        body: { status: 'finished', confirm_split: false },
      }),
    ]);
  });

  it('keeps an edited row in place until Re-sort (n)', async () => {
    stubViewport(1280);
    let edited = false;
    const [backlog] = LIBRARY.groups.filter((group) => group.key === 'backlog');
    const resorted = {
      ...LIBRARY,
      groups: LIBRARY.groups.map((group) =>
        group === backlog ? { ...group, items: [MYSTERY, { ...SILENT_HILL, priority: 9 }] } : group,
      ),
    };
    stubApi({
      'GET /api/library': () => (edited ? resorted : LIBRARY),
      'PATCH /api/entries/*': () => {
        edited = true;
        return {};
      },
    });
    renderPage();
    await screen.findByText(/sorted by/);
    const order = () =>
      screen
        .getAllByRole('link')
        .map((link) => link.textContent)
        .filter((text) => text === 'Silent Hill' || text === 'Mystery Game');
    expect(order()).toEqual(['Silent Hill', 'Mystery Game']);
    expect(screen.queryByRole('button', { name: /Re-sort/ })).not.toBeInTheDocument();

    fireEvent.change(screen.getByRole('combobox', { name: 'Priority of Silent Hill' }), {
      target: { value: '9' },
    });
    const resort = await screen.findByRole('button', { name: 'Re-sort (1)' });
    // The cell shows the new value, but the row keeps its place, marked as moved.
    expect(screen.getByRole('combobox', { name: 'Priority of Silent Hill' })).toHaveValue('9');
    expect(order()).toEqual(['Silent Hill', 'Mystery Game']);
    expect(
      screen.getByRole('combobox', { name: 'Priority of Silent Hill' }).closest('tr'),
    ).toHaveClass('moved');

    fireEvent.click(resort);
    expect(order()).toEqual(['Mystery Game', 'Silent Hill']);
    expect(screen.queryByRole('button', { name: /Re-sort/ })).not.toBeInTheDocument();
  });

  it('tips the rating sort toward quality in the sort policy editor (round 4, S30)', async () => {
    stubViewport(1280);
    const rated = {
      ...POLICY,
      id: 'p-lib',
      name: 'Library order',
      config: {
        ...POLICY.config,
        groups: [
          ...POLICY.config.groups,
          {
            key: 'finished',
            label: 'Finished',
            status: ['finished' as const],
            sort: [
              { key: 'hof' as const, descending: false },
              { key: 'rating' as const, descending: true },
            ],
          },
        ],
        quality_share: 0.5,
      },
    };
    const { calls } = stubApi({
      'GET /api/library': { ...LIBRARY, policy_id: 'p-lib', policy_name: 'Library order' },
      'GET /api/sort-policies': [POLICY, rated],
      'PATCH /api/sort-policies/*': rated,
    });
    renderPage();
    await screen.findByText(/sorted by/);
    // Not on the page itself any more: it lives in the sort policy editor.
    expect(screen.queryByRole('slider', { name: /Quality share/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Sort policy' }));
    const editor = await screen.findByRole('complementary', { name: 'Sort policy editor' });
    const slider = within(editor).getByRole('slider', { name: 'Quality share of the rating' });
    expect(within(editor).getByTestId('quality-share')).toHaveTextContent('equal');

    fireEvent.change(slider, { target: { value: '70' } });
    expect(within(editor).getByTestId('quality-share')).toHaveTextContent('70 % quality');
    expect(writes(calls)).toEqual([]); // saved with the policy, not on its own
    fireEvent.click(within(editor).getByRole('button', { name: 'Save' }));

    await waitFor(() => {
      expect(writes(calls).map((call) => call.path)).toEqual(['/api/sort-policies/p-lib']);
    });
    const body = writes(calls)[0]?.body as { config: { quality_share: number } };
    expect(body.config.quality_share).toBe(0.7);
  });

  it('hides the rating slider when the policy sorts by no rating', async () => {
    stubViewport(1280);
    stubApi();
    renderPage();
    await screen.findByText(/sorted by/);
    fireEvent.click(screen.getByRole('button', { name: 'Sort policy' }));
    await screen.findByRole('complementary', { name: 'Sort policy editor' });
    expect(screen.queryByRole('slider', { name: /Quality share/ })).not.toBeInTheDocument();
  });

  it('pins a row', async () => {
    stubViewport(1280);
    const { calls } = stubApi();
    renderPage();
    await screen.findByText(/sorted by/);

    fireEvent.click(screen.getByRole('button', { name: 'Pin Silent Hill' }));
    await waitFor(() => {
      expect(writes(calls)).toEqual([
        expect.objectContaining({
          method: 'PUT',
          path: `/api/entries/${SILENT_HILL.entry_id}/pin`,
        }),
      ]);
    });
  });

  it('keeps phone rows read-only', async () => {
    stubViewport(400);
    stubApi();
    renderPage();
    await screen.findByText(/sorted by/);

    expect(screen.queryByRole('combobox', { name: /Priority of/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sort policy' })).not.toBeInTheDocument();
  });

  it('edits the sort policy with a live preview, saves it and sets a default', async () => {
    stubViewport(1280);
    const { calls } = stubApi();
    renderPage();
    await screen.findByText(/sorted by/);

    fireEvent.click(screen.getByRole('button', { name: 'Sort policy' }));
    const editor = await screen.findByRole('complementary', { name: 'Sort policy editor' });
    expect(within(editor).getByText(/Tick a row/)).toBeInTheDocument();

    // Tick the row: the preview follows the ticked rows (S12.6).
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select Mystery Game' }));
    const preview = within(editor).getByRole('region', { name: 'Preview' });
    expect(preview).toHaveTextContent('Preview: Mystery Game');
    expect(preview).toHaveTextContent('Group' + 'Backlog');

    fireEvent.change(within(editor).getByRole('slider', { name: /Priority/ }), {
      target: { value: '1' },
    });
    const total = within(preview).getByRole('rowheader', { name: 'Score' }).parentElement;
    expect(total).toHaveTextContent(`now ${String(MYSTERY.breakdown.total)}10.6`);

    expect(within(editor).getByRole('button', { name: 'Default for games' })).toBeDisabled();
    fireEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(writes(calls)[0]).toMatchObject({
      method: 'PATCH',
      path: '/api/sort-policies/p-sheet',
      body: {
        name: 'Spreadsheet order',
        config: { weights: { length: 0.05, priority: 1, owned: 0 } },
      },
    });

    fireEvent.change(within(editor).getByRole('combobox', { name: 'Policy' }), {
      target: { value: OTHER_POLICY.id },
    });
    expect(await screen.findByText(/sorted by Shortest first/)).toBeInTheDocument();
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument();
    fireEvent.click(within(editor).getByRole('button', { name: 'Set as the games default' }));
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(2);
    });
    expect(writes(calls)[1]).toMatchObject({
      method: 'PUT',
      path: '/api/sort-policies/defaults/game',
      body: { policy_id: 'p-short' },
    });
  });

  it('deletes a sort policy, and shows why a default one cannot be deleted', async () => {
    stubViewport(1280);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const { calls } = stubApi({
      'DELETE /api/sort-policies/p-sheet': Response.json(
        { detail: 'the policy is the default for: all, game' },
        { status: 409 },
      ),
      'DELETE /api/sort-policies/p-short': new Response(null, { status: 204 }),
    });
    renderPage();
    await screen.findByText(/sorted by/);
    fireEvent.click(screen.getByRole('button', { name: 'Sort policy' }));
    const editor = await screen.findByRole('complementary', { name: 'Sort policy editor' });

    fireEvent.click(within(editor).getByRole('button', { name: 'Delete…' }));
    expect(await within(editor).findByRole('alert')).toHaveTextContent(
      'Could not delete: the policy is the default for: all, game',
    );

    fireEvent.change(within(editor).getByRole('combobox', { name: 'Policy' }), {
      target: { value: OTHER_POLICY.id },
    });
    await screen.findByText(/sorted by Shortest first/);
    fireEvent.click(within(editor).getByRole('button', { name: 'Delete…' }));
    await waitFor(() => {
      expect(writes(calls).at(-1)).toMatchObject({
        method: 'DELETE',
        path: '/api/sort-policies/p-short',
      });
    });
    // The table goes back to the default policy.
    expect(await screen.findByText(/sorted by Spreadsheet order/)).toBeInTheDocument();
    confirm.mockRestore();
  });

  it('reorders group rules in the editor', async () => {
    stubViewport(1280);
    stubApi();
    renderPage();
    await screen.findByText(/sorted by/);
    fireEvent.click(screen.getByRole('button', { name: 'Sort policy' }));
    const editor = await screen.findByRole('complementary', { name: 'Sort policy editor' });

    fireEvent.click(within(editor).getByRole('button', { name: 'Move Unreleased up' }));
    const labels = within(editor)
      .getAllByRole('textbox', { name: /^Group \d label$/ })
      .map((input) => (input as HTMLInputElement).value);
    expect(labels).toEqual(['🏆 All-time', 'Unreleased', 'Backlog']);
    expect(within(editor).getByRole('button', { name: 'Save' })).toBeEnabled();
  });

  it('re-fetches covers for the checked rows and lists the ones left unchanged', async () => {
    stubViewport(1280);
    const { calls } = stubApi({
      'POST /api/covers/bulk-refetch': jobStarted('j-bulk'),
      'GET /api/jobs/j-bulk': makeJob({
        id: 'j-bulk',
        result: {
          fetched: 1,
          exhausted: 1,
          failed: 0,
          entries: [
            { entry_id: SILENT_HILL.entry_id, status: 'fetched', message: null },
            { entry_id: MYSTERY.entry_id, status: 'exhausted', message: 'Nothing new to try.' },
          ],
        },
      }),
    });
    renderPage();
    await screen.findByText(/sorted by Spreadsheet order/);
    const loadsBefore = libraryLoads(calls);

    expect(screen.getByRole('button', { name: 'Re-fetch covers' })).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select Silent Hill' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Select Mystery Game' }));
    expect(screen.getByText('2 selected')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Re-fetch covers' }));

    const toast = await screen.findByText(/Covers re-fetched: 1 fetched, 1 exhausted, 0 failed/);
    expect(toast.parentElement).toHaveTextContent('Mystery Game: Nothing new to try.');
    expect(writes(calls)).toEqual([
      expect.objectContaining({
        path: '/api/covers/bulk-refetch',
        body: { entry_ids: [SILENT_HILL.entry_id, MYSTERY.entry_id] },
      }),
    ]);
    expect(screen.getByText('0 selected')).toBeInTheDocument();
    await waitFor(() => {
      expect(libraryLoads(calls)).toBeGreaterThan(loadsBefore);
    });
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByText(/Covers re-fetched/)).not.toBeInTheDocument();
  });

  it('selects every row at once', async () => {
    stubViewport(1280);
    stubApi();
    renderPage();
    await screen.findByText(/sorted by Spreadsheet order/);

    fireEvent.click(screen.getByRole('button', { name: 'Select all' }));

    expect(screen.getByText('4 selected')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Select all' })).not.toBeInTheDocument();
  });
});
