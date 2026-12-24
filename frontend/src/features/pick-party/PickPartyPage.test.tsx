import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { Link, MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { ownerState, SWIPE_STATE } from './__fixtures__/party.ts';
import type { PartyCandidate } from './pickPartyApi.ts';
import { PickPartyProvider } from './PickPartyContext.tsx';
import { PickPartyPage } from './PickPartyPage.tsx';
import { setupProblem, toSetupIn, type SetupDraft } from './setupDraft.ts';

const CANDIDATES: PartyCandidate[] = [
  {
    entry_id: 'e-1',
    title: 'Pinned Game',
    original_title: 'Pinned Game',
    polish_title: null,
    year: 2019,
    status: 'backlog',
    priority: 3,
    pinned: true,
    score: 4.5,
    thumb_url: '/thumb/1',
  },
  {
    entry_id: 'e-2',
    title: 'Paused Game',
    original_title: 'Paused Game',
    polish_title: 'Gra wstrzymana',
    year: 2020,
    status: 'paused',
    priority: null,
    pinned: false,
    score: 9,
    thumb_url: '/thumb/2',
  },
];

function app() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/pick-party']}>
        <PickPartyProvider>
          <Routes>
            <Route
              path="pick-party"
              element={
                <>
                  <Link to="/library">Library</Link>
                  <PickPartyPage />
                </>
              }
            />
            <Route
              path="library"
              element={
                <>
                  <p>The library</p>
                  <Link to="/pick-party">Pick party</Link>
                </>
              }
            />
          </Routes>
        </PickPartyProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('the Pick party page', () => {
  it('starts a party, keeps it across in-app navigation, and loses it on a reload', async () => {
    const owner = ownerState(SWIPE_STATE);
    const api = fakeApi({
      'GET /api/pick-party/candidates': CANDIDATES,
      'POST /api/pick-party': owner,
      'GET /api/pick-party/p-1': owner,
    });
    const { unmount } = render(app());
    const list = await screen.findByRole('list', { name: 'Candidates' });
    expect(await within(list).findAllByRole('checkbox')).toHaveLength(2);
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled();
    fireEvent.click(within(list).getByRole('checkbox', { name: /Pinned Game/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));

    expect(await screen.findByRole('img', { name: 'QR code of the guest link' })).toHaveAttribute(
      'src',
      '/api/pick-party/p-1/qr.svg',
    );
    expect(screen.getByText(owner.guest_url)).toBeInTheDocument();
    const created = api.calls.find((c: FakeCall) => c.method === 'POST');
    expect(created?.body).toEqual({ medium: 'game', entry_ids: ['e-1'], new_works: [] });

    fireEvent.click(screen.getByRole('link', { name: 'Library' }));
    expect(await screen.findByText('The library')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', { name: 'Pick party' }));
    expect(await screen.findByRole('group', { name: 'Alpha' })).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method === 'POST')).toHaveLength(1);

    unmount(); // a full reload: the in-app memory is gone
    render(app());
    expect(await screen.findByRole('list', { name: 'Candidates' })).toBeInTheDocument();
    expect(screen.queryByRole('img', { name: 'QR code of the guest link' })).toBeNull();
  });

  it('resumes a party still running on the server after a reload (K.37)', async () => {
    const owner = ownerState(SWIPE_STATE);
    fakeApi({
      'GET /api/pick-party/candidates': CANDIDATES,
      'GET /api/pick-party': [
        { party_id: 'p-1', medium: 'game', phase: 'swipe', round: 1, seconds_left: 540 },
      ],
      'GET /api/pick-party/p-1': owner,
    });
    render(app());

    const running = await screen.findByRole('region', { name: 'Running parties' });
    expect(
      within(running).getByText(/Games · round 1 · swipe · ends in 9 min/),
    ).toBeInTheDocument();
    fireEvent.click(within(running).getByRole('button', { name: 'Resume' }));

    expect(
      await screen.findByRole('img', { name: 'QR code of the guest link' }),
    ).toBeInTheDocument();
    expect(screen.getByText(/The party ends 10 min from now/)).toBeInTheDocument();
  });

  it('goes from "no match" back to the setup with the ticks kept', async () => {
    const noMatch = { ...ownerState({ ...SWIPE_STATE, phase: 'no_match' }), entry_ids: ['e-2'] };
    const restarted = ownerState({ ...SWIPE_STATE, round: 2 });
    const api = fakeApi({
      'GET /api/pick-party/candidates': CANDIDATES,
      'POST /api/pick-party': noMatch,
      'GET /api/pick-party/p-1': noMatch,
      'POST /api/pick-party/p-1/restart': restarted,
    });
    render(app());
    const list = await screen.findByRole('list', { name: 'Candidates' });
    fireEvent.click(await within(list).findByRole('checkbox', { name: /Paused Game/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));
    fireEvent.click(await screen.findByRole('button', { name: 'New set' }));

    const again = await screen.findByRole('list', { name: 'Candidates' });
    expect(await within(again).findByRole('checkbox', { name: /Paused Game/ })).toBeChecked();
    expect(within(again).getByRole('checkbox', { name: /Pinned Game/ })).not.toBeChecked();
    fireEvent.click(within(again).getByRole('checkbox', { name: /Pinned Game/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Start the new set' }));
    await waitFor(() =>
      expect(api.calls.find((c) => c.path === '/api/pick-party/p-1/restart')?.body).toEqual({
        entry_ids: ['e-2', 'e-1'],
        new_works: [],
      }),
    );
  });

  it('asks for confirmation before ending the party', async () => {
    const owner = ownerState(SWIPE_STATE);
    const api = fakeApi({
      'GET /api/pick-party/candidates': CANDIDATES,
      'POST /api/pick-party': owner,
      'GET /api/pick-party/p-1': owner,
      'DELETE /api/pick-party/p-1': new Response(null, { status: 204 }),
    });
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true);
    render(app());
    const list = await screen.findByRole('list', { name: 'Candidates' });
    const [first] = await within(list).findAllByRole('checkbox');
    if (!first) throw new Error('no candidate');
    fireEvent.click(first);
    fireEvent.click(screen.getByRole('button', { name: 'Start' }));
    const end = await screen.findByRole('button', { name: 'End party' });
    fireEvent.click(end);
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(false);
    fireEvent.click(end);
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(await screen.findByRole('list', { name: 'Candidates' })).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === 'DELETE')).toBe(true);
  });
});

describe('the setup draft', () => {
  const work = {
    key: 'steam:1',
    title: 'New One',
    polish_title: null,
    release_date: null,
    release_precision: 'unknown' as const,
    external_ids: { steam: '1' },
    cover_url: null,
    choice: null,
    priority: null,
  };

  it('needs a choice for every new work and a PRIORITY to add one to the backlog', () => {
    const empty: SetupDraft = { entryIds: [], newWorks: [] };
    expect(setupProblem(empty)).toMatch(/Tick at least one/);
    expect(setupProblem({ entryIds: [], newWorks: [work] })).toMatch(/Choose what happens/);
    const adding = { ...work, choice: 'add_to_backlog' as const };
    expect(setupProblem({ entryIds: [], newWorks: [adding] })).toMatch(/PRIORITY/);
    const ready = { entryIds: ['e'], newWorks: [{ ...adding, priority: 4 }] };
    expect(setupProblem(ready)).toBeNull();
    expect(toSetupIn(ready).new_works[0]).toMatchObject({ choice: 'add_to_backlog', priority: 4 });
    const oneTime = {
      entryIds: [],
      newWorks: [{ ...work, choice: 'one_time' as const, priority: 9 }],
    };
    expect(toSetupIn(oneTime).new_works[0]?.priority).toBeNull();
  });
});
