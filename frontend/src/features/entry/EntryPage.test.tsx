import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import {
  PERIODS,
  PLATFORMS,
  hofItem,
  makeEntry,
  makeHof,
  makeSession,
} from './__fixtures__/entry.ts';
import { makeItem } from '../library/__fixtures__/library.ts';
import { EntryPage } from './EntryPage.tsx';
import { OverCapTrimsProvider } from './OverCapTrimsProvider.tsx';

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/entries/e-1']}>
        <OverCapTrimsProvider>
          <Routes>
            <Route path="/entries/:entryId" element={<EntryPage />} />
            <Route path="/library/:medium" element={<p>Library page</p>} />
          </Routes>
        </OverCapTrimsProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function stubApi(routes: Record<string, object> = {}) {
  return fakeApi({
    'GET /api/entries/e-1': makeEntry(),
    'GET /api/periods': PERIODS,
    'GET /api/platforms': PLATFORMS,
    'GET /api/library': { groups: [] },
    'GET /api/hall-of-fame': makeHof(),
    ...routes,
  });
}

function writes(calls: readonly FakeCall[]) {
  return calls.filter((call) => call.method !== 'GET');
}

const TOP_TEN = Array.from({ length: 10 }, (_, i) => hofItem(i));

function conflict(reason: 'full' | 'over_cap', candidates = TOP_TEN) {
  return Response.json(
    { detail: { message: `The list is ${reason}.`, reason, candidates, cap: 10, n: 40 } },
    { status: 409 },
  );
}

describe('EntryPage', () => {
  it('goes back to the page the entry was opened from (ADR-0022)', async () => {
    stubApi();
    window.sessionStorage.setItem('mediary.returnPoint', '{"path":"/library/game","idx":0}');
    window.history.replaceState({ idx: 1 }, '');
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/library/game', '/entries/e-1']} initialIndex={1}>
          <Routes>
            <Route path="/entries/:entryId" element={<EntryPage />} />
            <Route path="/library/:medium" element={<p>Library page</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByRole('button', { name: '← Go back' }));
    expect(await screen.findByText('Library page')).toBeInTheDocument();
    window.history.replaceState(null, '');
  });

  it('links to the library when the entry was opened directly', async () => {
    stubApi();
    renderPage();
    expect(await screen.findByRole('link', { name: '← Library' })).toHaveAttribute(
      'href',
      '/library/game',
    );
    expect(screen.queryByRole('button', { name: '← Go back' })).not.toBeInTheDocument();
  });

  it('sets the protection switch and shows the badge (stage 48)', async () => {
    const { calls } = stubApi({
      'PATCH /api/entries/e-1': { ...makeEntry(), protected: true, protected_effective: true },
    });
    renderPage();
    const select = await screen.findByRole('combobox', { name: 'Protection' });
    expect(select).toHaveValue('default');
    expect(screen.queryByText('🛡 Protected')).not.toBeInTheDocument();
    fireEvent.change(select, { target: { value: 'on' } });
    await waitFor(() => {
      expect(writes(calls)).toEqual([
        expect.objectContaining({
          method: 'PATCH',
          path: '/api/entries/e-1',
          body: { protected: true },
        }),
      ]);
    });
    fireEvent.change(select, { target: { value: 'default' } });
    await waitFor(() => {
      expect(writes(calls).at(-1)).toEqual(expect.objectContaining({ body: { protected: null } }));
    });
  });

  it('shows a protected entry with a badge and Enrich disabled (stage 48)', async () => {
    stubApi({
      'GET /api/entries/e-1': { ...makeEntry(), protected: null, protected_effective: true },
    });
    renderPage();
    expect(await screen.findByText('🛡 Protected')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Protection' })).toHaveDisplayValue(
      'Medium default (protected)',
    );
    fireEvent.click(screen.getByRole('tab', { name: 'Details' }));
    expect(await screen.findByRole('button', { name: 'Enrich / refresh' })).toBeDisabled();
    expect(screen.getByRole('note')).toHaveTextContent('Unprotect it');
  });

  it('hides the entry from friends with the checkbox (stage 40)', async () => {
    const { calls } = stubApi({
      'PATCH /api/entries/e-1': { ...makeEntry(), hidden_from_friends: true },
    });
    renderPage();
    const box = await screen.findByRole('checkbox', { name: 'Hide from export' });
    expect(box).not.toBeChecked();
    fireEvent.click(box);
    await waitFor(() => {
      expect(writes(calls)).toEqual([
        expect.objectContaining({
          method: 'PATCH',
          path: '/api/entries/e-1',
          body: { hidden_from_friends: true },
        }),
      ]);
    });
  });

  it('shows the cover header, sessions newest first and the details tab', async () => {
    const entry = makeEntry({
      sessions: [
        makeSession({ id: 's-old', sequence: 0, note: 'First run' }),
        makeSession({ id: 's-new', sequence: 1, status: 'in_progress', note: 'Second run' }),
      ],
      hof: {
        all_time: true,
        all_time_position: 2,
        period_favourites: [{ period_id: 'p-2023', period_name: '2023', session_id: 's-old' }],
      },
    });
    stubApi({ 'GET /api/entries/e-1': entry });
    renderPage();

    expect(await screen.findByRole('heading', { name: /Outer Wilds/ })).toBeInTheDocument();
    expect(screen.getByText('(2019)')).toBeInTheDocument();
    expect(screen.getByText(/All-time #3/)).toBeInTheDocument();
    expect(screen.getByText(/❤️ 2023/)).toBeInTheDocument();
    const header = screen.getByRole('banner');
    expect(within(header).getByRole('img', { name: 'Quality: 4 of 5 stars' })).toBeInTheDocument();

    const cards = screen.getAllByRole('listitem', { name: /Session/ });
    expect(cards.map((card) => card.getAttribute('aria-label'))).toEqual([
      'Session 2',
      'Session 1',
    ]);
    const [newest, oldest] = cards as [HTMLElement, HTMLElement];
    expect(within(newest).getByText('Second run')).toBeInTheDocument();
    expect(within(oldest).getByText('Mar 2023 → 20 Mar 2023')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: 'Details' }));
    expect(screen.getByRole('link', { name: '753640' })).toHaveAttribute(
      'href',
      'https://store.steampowered.com/app/753640',
    );
    expect(screen.getByRole('link', { name: 'Game data from RAWG' })).toBeInTheDocument();
    expect(screen.getByText('Mobius Digital')).toBeInTheDocument();
  });

  it('edits a session: dates with precision, half-star ratings and the note', async () => {
    const { calls } = stubApi({ 'PATCH /api/sessions/*': makeEntry() });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));

    const form = screen.getByRole('form', { name: 'Edit session' });
    fireEvent.change(within(form).getByRole('combobox', { name: 'Finish precision' }), {
      target: { value: 'month' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Quality 2.5' }));
    fireEvent.change(within(form).getByRole('textbox', { name: /Thoughts note/ }), {
      target: { value: 'Even better the second time.' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }));

    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(writes(calls)[0]).toMatchObject({
      method: 'PATCH',
      path: '/api/sessions/s-1',
      body: {
        confirm_split: false,
        finish_date: '2023-03-01',
        finish_precision: 'month',
        quality: 2.5,
        note: 'Even better the second time.',
      },
    });
    expect(screen.queryByRole('form', { name: 'Edit session' })).not.toBeInTheDocument();
  });

  it("edits PROGRESS in the medium's unit and shows it on the session", async () => {
    const { calls } = stubApi({
      'GET /api/entries/e-1': makeEntry({ sessions: [makeSession({ progress: 12.5 })] }),
      'PATCH /api/sessions/*': makeEntry(),
    });
    renderPage();
    expect(await screen.findByText('Progress 12.5 hours')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));

    const form = screen.getByRole('form', { name: 'Edit session' });
    const progress = within(form).getByRole('spinbutton', { name: 'Progress (hours)' });
    expect(progress).toHaveValue(12.5);
    fireEvent.change(progress, { target: { value: '30' } });
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }));

    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(writes(calls)[0]?.body).toEqual({ confirm_split: false, progress: 30 });
  });

  it("edits a TV session's PROGRESS in episodes out of the show", async () => {
    const show = makeEntry({
      work: {
        ...makeEntry().work,
        medium: 'tv',
        title: 'Harbour Lights',
        length: 1080,
        length_unit: 'minutes',
        progress_unit: 'episodes',
        progress_total: 24,
      },
      sessions: [makeSession({ status: 'in_progress', progress: 12 })],
    });
    const { calls } = stubApi({ 'GET /api/entries/e-1': show, 'PATCH /api/sessions/*': show });
    renderPage();
    expect(await screen.findByText('Progress 12 / 24 episodes')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));

    const form = screen.getByRole('form', { name: 'Edit session' });
    const progress = within(form).getByRole('spinbutton', { name: 'Progress (episodes) / 24' });
    expect(progress).toHaveAttribute('max', '24');
    expect(progress).toHaveAttribute('step', '1');
    fireEvent.change(progress, { target: { value: '13' } });
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }));

    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(writes(calls)[0]?.body).toEqual({ confirm_split: false, progress: 13 });
  });

  it('deletes the entry after confirming, then goes to the library', async () => {
    const { calls } = stubApi({
      'DELETE /api/entries/e-1': { over_cap_periods: [] },
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Delete entry…' }));

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText(/1 session/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(writes(calls)).toHaveLength(0);

    fireEvent.click(screen.getByRole('button', { name: 'Delete entry…' }));
    fireEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete entry' }),
    );
    expect(await screen.findByText('Library page')).toBeInTheDocument();
    expect(writes(calls)).toEqual([
      expect.objectContaining({ method: 'DELETE', path: '/api/entries/e-1' }),
    ]);
  });

  it('merges a duplicate into the picked entry and opens it (K.10)', async () => {
    const kept = makeEntry({ id: 'e-2', work: { ...makeEntry().work, title: 'The Witcher 3' } });
    const library = {
      groups: [
        {
          key: 'finished',
          label: 'Finished',
          count: 2,
          items: [
            makeItem({ entry_id: 'e-1', title: 'The Witcher III' }),
            makeItem({ entry_id: 'e-2', title: 'The Witcher 3' }),
          ],
        },
      ],
    };
    const { calls } = stubApi({
      'GET /api/library': library,
      'POST /api/entries/e-1/merge': { entry: kept, moved: { sessions: 1 }, kept: [] },
      'GET /api/entries/e-2': kept,
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Merge into…' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText(/Entry to keep/), {
      target: { value: 'witcher' },
    });
    // Never itself: only the other Witcher is offered.
    const offered = await within(dialog).findAllByRole('button', { name: /Witcher/ });
    expect(offered.map((b) => b.textContent)).toEqual([expect.stringContaining('The Witcher 3')]);
    fireEvent.click(offered[0] as HTMLElement);
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Merge' }));

    await waitFor(() => {
      expect(writes(calls)).toEqual([
        expect.objectContaining({
          method: 'POST',
          path: '/api/entries/e-1/merge',
          body: { target_entry_id: 'e-2' },
        }),
      ]);
    });
    expect(await screen.findByRole('heading', { name: /The Witcher 3/, level: 1 })).toBeTruthy();
  });

  it('confirms an unsplit session and queues a replay', async () => {
    const entry = makeEntry({
      unsplit: true,
      sessions: [
        makeSession({
          unsplit: true,
          imported_scores: [
            { source: 'spreadsheet', value: 4, scale_min: 1, scale_max: 5, rated_on: null },
          ],
        }),
      ],
    });
    const { calls } = stubApi({
      'GET /api/entries/e-1': entry,
      'PATCH /api/sessions/*': makeEntry(),
      'POST /api/entries/e-1/sessions': makeEntry(),
    });
    renderPage();

    expect(await screen.findByText(/Imported: 4 \/ 5 \(spreadsheet\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Delete' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Confirm split' }));
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(writes(calls)[0]?.body).toEqual({ confirm_split: true });

    fireEvent.click(screen.getByRole('button', { name: /Queue a replay/ }));
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(2);
    });
    expect(writes(calls)[1]).toMatchObject({
      method: 'POST',
      path: '/api/entries/e-1/sessions',
      body: undefined,
    });
  });

  it('asks which entry to remove when the 🏆 list is full, then adds with the replacement', async () => {
    let attempts = 0;
    const { calls } = stubApi({
      'POST /api/hall-of-fame/all-time': (call: FakeCall) => {
        attempts += 1;
        const body = call.body as { replace_entry_id: string | null };
        return body.replace_entry_id ? makeHof() : conflict('full');
      },
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Add to 🏆' }));

    const dialog = await screen.findByRole('dialog', { name: /all-time list is full/ });
    expect(within(dialog).getByText('The list is full.')).toBeInTheDocument();
    const replace = within(dialog).getByRole('button', { name: 'Replace and add' });
    expect(replace).toBeDisabled();
    fireEvent.click(within(dialog).getByRole('radio', { name: '4. Top 3' }));
    fireEvent.click(replace);

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(attempts).toBe(2);
    expect(writes(calls).map((call) => call.body)).toEqual([
      { entry_id: 'e-1', replace_entry_id: null },
      { entry_id: 'e-1', replace_entry_id: 'e-top-3' },
    ]);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('cancels the full dialog without changing anything', async () => {
    const { calls } = stubApi({ 'POST /api/hall-of-fame/all-time': () => conflict('full') });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Add to 🏆' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(writes(calls)).toHaveLength(1);
  });

  it('trims an OVER CAP ❤️ list, then adds the session', async () => {
    const twelve = Array.from({ length: 12 }, (_, i) => ({
      ...hofItem(i),
      session_id: `s-top-${String(i)}`,
    }));
    let trimmed = false;
    const { calls } = stubApi({
      'GET /api/hall-of-fame': makeHof({
        periods: [
          {
            period_id: 'p-2023',
            period_name: '2023',
            cap: 10,
            n: 40,
            over_cap: true,
            items: twelve,
          },
        ],
      }),
      'POST /api/hall-of-fame/period-favourites': () =>
        trimmed ? makeHof() : conflict('over_cap', twelve),
      'POST /api/hall-of-fame/period-favourites/p-2023/trim': () => {
        trimmed = true;
        return makeHof();
      },
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: /Add to period favourites/ }));

    const dialog = await screen.findByRole('dialog', { name: /❤️ 2023 is over its cap/ });
    expect(await within(dialog).findByText(/Remove at least 2/)).toBeInTheDocument();
    // Stage 45: the cap follows what was played in the PERIOD.
    expect(within(dialog).getByText('❤️ 12 / 10 · 40 played → 10 slots')).toBeInTheDocument();
    // The session's toggle shows the list's count and cap, red when over it.
    const slots = screen.getByText(/❤️ 12 \/ 10 · over cap/);
    expect(slots).toHaveClass('over-cap');
    expect(slots).toHaveAttribute('title', '40 played → 10 slots');
    fireEvent.click(within(dialog).getByRole('checkbox', { name: '1. Top 0' }));
    const trim = within(dialog).getByRole('button', { name: 'Remove 1 and add' });
    expect(trim).toBeDisabled();
    fireEvent.click(within(dialog).getByRole('checkbox', { name: '2. Top 1' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove 2 and add' }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(writes(calls).map((call) => [call.path, call.body])).toEqual([
      [
        '/api/hall-of-fame/period-favourites',
        { session_id: 's-1', period_id: 'p-2023', replace_session_id: null },
      ],
      [
        '/api/hall-of-fame/period-favourites/p-2023/trim',
        { medium: 'game', session_ids: ['s-top-0', 's-top-1'] },
      ],
      [
        '/api/hall-of-fame/period-favourites',
        { session_id: 's-1', period_id: 'p-2023', replace_session_id: null },
      ],
    ]);
  });

  it('offers a remove-only trim when a session edit leaves a ❤️ list over its cap (stage 49)', async () => {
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
    const { calls } = stubApi({
      'PATCH /api/sessions/*': { ...makeEntry(), over_cap_periods: [overCap] },
      'POST /api/hall-of-fame/period-favourites/p-2024/trim': makeHof(),
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const form = screen.getByRole('form', { name: 'Edit session' });
    fireEvent.change(within(form).getByRole('combobox', { name: 'Finish precision' }), {
      target: { value: 'month' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }));

    const dialog = await screen.findByRole('dialog', { name: /❤️ 2024 is over its cap/ });
    expect(within(dialog).getByText('❤️ 2 / 1 · 2 played → 1 slot')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('checkbox', { name: '1. Top 0' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove 1' }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(writes(calls).map((call) => call.path)).toEqual([
      '/api/sessions/s-1',
      '/api/hall-of-fame/period-favourites/p-2024/trim',
    ]);
    expect(writes(calls)[1]?.body).toEqual({ medium: 'game', session_ids: ['s-top-0'] });
  });

  it('keeps the trim open after deleting an entry that shrank a ❤️ cap (stage 51)', async () => {
    const { calls } = stubApi({
      'DELETE /api/entries/e-1': { over_cap_periods: [overCap2024()] },
      'POST /api/hall-of-fame/period-favourites/p-2024/trim': makeHof(),
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Delete entry…' }));
    fireEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete entry' }),
    );

    expect(await screen.findByText('Library page')).toBeInTheDocument();
    const dialog = await screen.findByRole('dialog', { name: /❤️ 2024 is over its cap/ });
    fireEvent.click(within(dialog).getByRole('checkbox', { name: '1. Top 0' }));
    fireEvent.click(within(dialog).getByRole('button', { name: 'Remove 1' }));
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(writes(calls).map((call) => call.path)).toEqual([
      '/api/entries/e-1',
      '/api/hall-of-fame/period-favourites/p-2024/trim',
    ]);
  });

  it('offers the trim after deleting a session that shrank a ❤️ cap (stage 51)', async () => {
    const played = makeSession({ id: 's-1', sequence: 0, status: 'finished' });
    const replay = makeSession({ id: 's-2', sequence: 1, status: 'backlog' });
    stubApi({
      'GET /api/entries/e-1': makeEntry({ sessions: [replay, played] }),
      'DELETE /api/sessions/*': { ...makeEntry(), over_cap_periods: [overCap2024()] },
    });
    vi.stubGlobal('confirm', () => true);
    renderPage();
    const [first] = await screen.findAllByRole('button', { name: 'Delete' });
    fireEvent.click(first as HTMLElement);
    expect(await screen.findByRole('dialog', { name: /❤️ 2024 is over its cap/ })).toBeVisible();
  });

  it('keeps the session draft and shows the error when a save is refused (stage 51)', async () => {
    const { calls } = stubApi({
      'PATCH /api/sessions/*': new Response(
        JSON.stringify({ detail: 'finish date is before the start date' }),
        { status: 422, headers: { 'content-type': 'application/json' } },
      ),
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const form = screen.getByRole('form', { name: 'Edit session' });
    fireEvent.change(within(form).getByRole('textbox', { name: /Thoughts note/ }), {
      target: { value: 'A long note I do not want to lose' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }));

    expect(await within(form).findByRole('alert')).toHaveTextContent(/before the start date/);
    expect(screen.getByRole('form', { name: 'Edit session' })).toBeInTheDocument();
    expect(within(form).getByRole('textbox', { name: /Thoughts note/ })).toHaveValue(
      'A long note I do not want to lose',
    );
    expect(writes(calls)).toHaveLength(1);
  });

  it('does not open a trim after a session edit with no list over its cap', async () => {
    const { calls } = stubApi({
      'PATCH /api/sessions/*': { ...makeEntry(), over_cap_periods: [] },
    });
    renderPage();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const form = screen.getByRole('form', { name: 'Edit session' });
    fireEvent.change(within(form).getByRole('combobox', { name: 'Finish precision' }), {
      target: { value: 'month' },
    });
    fireEvent.click(within(form).getByRole('button', { name: 'Save' }));
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('edits copies and want lines in the details tab (stage 31)', async () => {
    const wanted = makeEntry({
      want_lines: [
        {
          id: 'w-1',
          platform_id: 'pl-gog',
          platform_name: 'GOG',
          platform_kind: 'store',
          format: 'digital',
          drm_free: true,
        },
      ],
    });
    const { calls } = stubApi({
      'POST /api/entries/e-1/copies': makeEntry(),
      'POST /api/entries/e-1/want-lines': wanted,
      'DELETE /api/want-lines/w-1': makeEntry(),
    });
    renderPage();
    fireEvent.click(await screen.findByRole('tab', { name: 'Details' }));
    await screen.findAllByRole('option', { name: 'Switch (Physical)' });
    // Round 4 (S26 note 4): a game is offered game platforms only; stage 31: never hardware.
    expect(screen.queryByRole('option', { name: /Blu-ray/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /DualSense/ })).not.toBeInTheDocument();
    // 23/12/2026: no format picker; the platform implies it. A copy is never "Either".
    expect(screen.queryByRole('combobox', { name: 'New copy format' })).not.toBeInTheDocument();
    const copyPicker = screen.getByRole('combobox', { name: 'New copy platform' });
    expect(within(copyPicker).queryByRole('option', { name: 'Either' })).not.toBeInTheDocument();
    fireEvent.change(copyPicker, { target: { value: 'pl-switch' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add copy' }));
    await waitFor(() => {
      expect(writes(calls)).toHaveLength(1);
    });

    // Want: the same platforms plus "No" and "Either"; picking one adds a line.
    const want = screen.getByRole('region', { name: 'Want' });
    const picker = within(want).getByRole('combobox', { name: 'Want' });
    expect(picker).toHaveDisplayValue('No');
    expect(within(picker).getByRole('option', { name: 'Either' })).toBeInTheDocument();
    expect(within(picker).getByRole('option', { name: 'GOG (Digital)' })).toBeInTheDocument();
    fireEvent.change(picker, { target: { value: 'pl-gog' } });
    expect(await within(want).findByText('DRM-free')).toBeInTheDocument();
    // Picking "No" on a line removes it.
    fireEvent.change(within(want).getByRole('combobox', { name: 'Want GOG' }), {
      target: { value: '' },
    });
    expect(await within(want).findByRole('combobox', { name: 'Want' })).toHaveDisplayValue('No');

    expect(writes(calls).map((call) => [call.method, call.path, call.body])).toEqual([
      ['POST', '/api/entries/e-1/copies', { platform_id: 'pl-switch' }],
      ['POST', '/api/entries/e-1/want-lines', { platform_id: 'pl-gog' }],
      ['DELETE', '/api/want-lines/w-1', undefined],
    ]);
  });
});

function overCap2024() {
  const two = [0, 1].map((i) => ({ ...hofItem(i), session_id: `s-top-${String(i)}` }));
  return {
    period_id: 'p-2024',
    period_name: '2024',
    message: '❤️ 2024 holds 2, over its cap of 1',
    reason: 'over_cap',
    candidates: two,
    cap: 1,
    n: 2,
  };
}
