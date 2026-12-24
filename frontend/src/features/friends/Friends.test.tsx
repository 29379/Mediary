import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import type {
  FriendComparison,
  FriendLibraryItem,
  FriendOut,
  FriendWorkOut,
} from '../../shared/api/client.ts';
import { FriendPage } from './FriendPage.tsx';
import { FriendsPage } from './FriendsPage.tsx';

const ANNA: FriendOut = {
  id: 'f-1',
  name: 'Anna',
  install_id: '00000000-0000-0000-0000-000000000001',
  last_import_at: '2026-12-23T10:00:00',
  last_exported_at: '2026-12-22T09:00:00',
  entries: { game: 7 },
};

function work(title: string, mine: boolean, overrides: Partial<FriendWorkOut> = {}): FriendWorkOut {
  return {
    friend_work_id: `w-${title}`,
    title,
    release_year: 2020,
    thumb: '/tile.webp',
    generated: true,
    my_entry_id: mine ? `e-${title}` : null,
    theirs: { quality: 4, enjoyment: 4.5, favourite: false },
    mine: mine ? { quality: 2, enjoyment: 2, favourite: false } : null,
    ...overrides,
  };
}

const LIBRARY_ITEM: FriendLibraryItem = {
  ...work('Hotel', false),
  status: 'finished',
  priority: null,
  copies: [{ platform: 'Switch', format: 'physical' }],
  want_lines: [],
  all_time: true,
  period_favourite: false,
  sessions: 1,
};

const COMPARISON: FriendComparison = {
  friend_id: 'f-1',
  friend_name: 'Anna',
  medium: 'game',
  shared: 3,
  shared_rated: { quality: 3, enjoyment: 3 },
  min_shared: 5,
  similarity: { quality: null, enjoyment: null },
  disagreements: { quality: [{ work: work('Alpha', true), difference: 2 }], enjoyment: [] },
  shared_favourites: [],
  picks: [work('Hotel', false)],
};

function renderAt(path: string, routes: Record<string, unknown>) {
  const api = fakeApi(routes as Record<string, object>);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/friends" element={<FriendsPage />} />
          <Route path="/friends/:friendId" element={<FriendPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return api;
}

describe('Friends tab', () => {
  it('imports a file as a job and lists the friend', async () => {
    let friends: FriendOut[] = [];
    const { calls } = renderAt('/friends', {
      'GET /api/friends': () => friends,
      'POST /api/friends/import': () => {
        friends = [ANNA];
        return { job_id: 'j-1' };
      },
      'GET /api/jobs/j-1': makeJob({
        kind: 'import:friend',
        result: { friend_name: 'Anna', created: true, warnings: [] },
      }),
    });
    expect(await screen.findByText(/No friends yet/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText('File path'), {
      target: { value: 'C:/imports/anna.mediary.json.gz' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Import' }));
    expect(await screen.findByRole('status')).toHaveProperty('textContent', 'Added Anna.');
    expect(await screen.findByRole('link', { name: 'Anna' })).toBeTruthy();
    expect(screen.getByText('7 games')).toBeTruthy();
    const post = calls.find((c) => c.method === 'POST');
    expect(post?.body).toEqual({ path: 'C:/imports/anna.mediary.json.gz', name: null });
  });

  it('removes a friend only after confirming', async () => {
    let friends = [ANNA];
    const { calls } = renderAt('/friends', {
      'GET /api/friends': () => friends,
      'DELETE /api/friends/f-1': () => {
        friends = [];
        return new Response(null, { status: 204 });
      },
    });
    fireEvent.click(await screen.findByRole('button', { name: 'Remove…' }));
    expect(calls.some((c) => c.method === 'DELETE')).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Remove' }));
    expect(await screen.findByText(/No friends yet/)).toBeTruthy();
  });

  it("shows the friend's library and adds a pick to my backlog", async () => {
    const { calls } = renderAt('/friends/f-1', {
      'GET /api/friends': [ANNA],
      'GET /api/friends/f-1/library': {
        friend_id: 'f-1',
        friend_name: 'Anna',
        medium: 'game',
        items: [LIBRARY_ITEM],
      },
      'POST /api/friends/f-1/works/*/add-to-backlog': (call: FakeCall) => {
        expect(call.body).toEqual({ priority: null }); // none picked
        return { entry_id: 'e-new', job_id: 'j-2' };
      },
    });
    const row = (await screen.findByText('Hotel')).closest('tr');
    if (!row) throw new Error('no row');
    expect(within(row).getByText('Switch (physical)')).toBeTruthy();
    expect(within(row).getByLabelText('All-time list')).toBeTruthy();
    fireEvent.click(within(row).getByRole('button', { name: 'Add to my backlog' }));
    expect(await within(row).findByRole('link', { name: 'Added ✓' })).toBeTruthy();
    expect(calls.some((c) => c.path === '/api/friends/f-1/works/w-Hotel/add-to-backlog')).toBe(
      true,
    );
  });

  it('compares with me: not enough overlap, disagreements and picks', async () => {
    renderAt('/friends/f-1?tab=compare', {
      'GET /api/friends': [ANNA],
      'GET /api/friends/f-1/compare': COMPARISON,
      'POST /api/friends/f-1/works/*/add-to-backlog': () =>
        Response.json(
          {
            detail: { message: 'Hotel is already in the library', entry_id: 'e-1', by_title: true },
          },
          { status: 409 },
        ),
    });
    expect(
      await screen.findAllByText(/not enough overlap \(3 of 5 shared ratings\)/, {
        selector: 'dd',
      }),
    ).toHaveLength(2);
    expect(screen.getByRole('link', { name: 'Alpha' }).getAttribute('href')).toBe(
      '/entries/e-Alpha',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Add to my backlog' }));
    expect((await screen.findByRole('link', { name: 'my library' })).getAttribute('href')).toBe(
      '/entries/e-1',
    );
  });

  it('adds a pick to my backlog with the PRIORITY picked (K.34, beta round)', async () => {
    const { calls } = renderAt('/friends/f-1?tab=compare', {
      'GET /api/friends': [ANNA],
      'GET /api/friends/f-1/compare': COMPARISON,
      'POST /api/friends/f-1/works/*/add-to-backlog': { entry_id: 'e-9', job_id: 'j-9' },
    });
    fireEvent.change(await screen.findByRole('combobox', { name: 'Priority for Hotel' }), {
      target: { value: '3' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Add to my backlog' }));

    expect(await screen.findByRole('link', { name: 'Added ✓' })).toBeInTheDocument();
    expect(calls.find((call) => call.method === 'POST')?.body).toEqual({ priority: 3 });
  });
});
