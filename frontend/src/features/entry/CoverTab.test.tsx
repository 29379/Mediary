import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import { jobStarted, makeJob } from '../../shared/api/__fixtures__/jobs.ts';
import type { EntryOut } from '../../shared/api/client.ts';
import { makeCandidate, makeCover } from '../covers/__fixtures__/covers.ts';
import { PERIODS, PLATFORMS, makeEntry, makeHof } from './__fixtures__/entry.ts';
import { EntryPage } from './EntryPage.tsx';

const OLD = makeCover({
  id: 'c-0',
  source: 'spreadsheet',
  method: 'manual',
  current: false,
  fetched_at: '2026-12-15T09:00:00',
});
const CURRENT = makeCover();

function stubApi(routes: Record<string, unknown> = {}, entry: () => EntryOut = () => ENTRY) {
  return fakeApi({
    'GET /api/entries/e-1': () => entry(),
    'GET /api/periods': PERIODS,
    'GET /api/platforms': PLATFORMS,
    'GET /api/library': { groups: [] },
    'GET /api/hall-of-fame': makeHof(),
    'GET /api/jobs/j-1': makeJob({ result: { status: 'fetched', cover_id: 'c-1' } }),
    ...(routes as Record<string, object>),
  });
}

const ENTRY = makeEntry({ covers: [OLD, CURRENT] });

async function openCoverTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/entries/e-1']}>
        <Routes>
          <Route path="/entries/:entryId" element={<EntryPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByRole('tab', { name: 'Cover' }));
}

function posts(calls: readonly FakeCall[]) {
  return calls.filter((call) => call.method === 'POST');
}

describe('Cover tab', () => {
  it('shows the current cover and the history, newest first', async () => {
    stubApi();
    await openCoverTab();

    expect(screen.getByRole('img', { name: 'Current cover' })).toHaveAttribute(
      'src',
      '/api/covers/files/full/c-1.webp',
    );
    const rows = within(screen.getByRole('list', { name: 'Cover history' })).getAllByRole(
      'listitem',
    );
    expect(rows[0]).toHaveTextContent('steam · 2026-12-16 · auto (saliency)current');
    expect(rows[1]).toHaveTextContent('spreadsheet · 2026-12-15 · manual');
  });

  it('re-fetches and says when nothing new is left', async () => {
    const { calls } = stubApi({
      'POST /api/entries/e-1/cover/fetch': jobStarted(),
      'GET /api/jobs/j-1': makeJob({
        result: { status: 'exhausted', message: 'Every candidate was tried.', cover_id: null },
      }),
    });
    await openCoverTab();

    fireEvent.click(screen.getByRole('button', { name: 'Re-fetch' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Every candidate was tried.');
    expect(posts(calls).map((call) => call.path)).toEqual(['/api/entries/e-1/cover/fetch']);
  });

  it('chooses another candidate', async () => {
    const { calls } = stubApi({
      'GET /api/entries/e-1/cover/candidates': {
        candidates: [
          makeCandidate(),
          makeCandidate({ url: 'https://cdn.example/x.jpg', tried: true }),
        ],
        warnings: ['rawg: no key'],
      },
      'POST /api/entries/e-1/cover/choose': jobStarted(),
    });
    await openCoverTab();

    fireEvent.click(screen.getByRole('button', { name: 'Choose another' }));
    const grid = await screen.findByRole('list', { name: 'Cover candidates' });
    expect(screen.getByText('rawg: no key')).toBeInTheDocument();
    expect(within(grid).getByText('tried')).toBeInTheDocument();
    fireEvent.click(within(grid).getAllByRole('button', { name: 'Use this' })[0] as HTMLElement);

    expect(await screen.findByRole('status')).toHaveTextContent(
      'The chosen image is now the cover.',
    );
    expect(posts(calls)[0]?.body).toEqual({ url: 'https://cdn.example/hero.jpg' });
  });

  it('crops the current cover by hand', async () => {
    const { calls } = stubApi({ 'POST /api/entries/e-1/cover/recrop': jobStarted() });
    await openCoverTab();

    fireEvent.click(screen.getByRole('button', { name: 'Crop by hand' }));
    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByRole('img')).toHaveAttribute('src', '/api/covers/c-1/original');
    fireEvent.keyDown(within(dialog).getByRole('group', { name: 'Crop area' }), {
      key: 'ArrowRight',
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Crop' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Cropped.');
    expect(posts(calls)[0]?.body).toEqual({ cover_id: 'c-1', box: [259, 0, 1699, 1080] });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('uploads a file as raw bytes, then opens the crop for the new cover', async () => {
    let uploaded = false;
    const NEW = makeCover({ id: 'c-2', source: 'upload', fetched_at: '2026-12-17T10:00:00' });
    const { fetchMock } = stubApi(
      {
        'POST /api/entries/e-1/cover/upload': () => {
          uploaded = true;
          return jobStarted();
        },
        'GET /api/jobs/j-1': makeJob({ result: { cover_id: 'c-2' } }),
      },
      () => (uploaded ? makeEntry({ covers: [OLD, { ...CURRENT, current: false }, NEW] }) : ENTRY),
    );
    await openCoverTab();

    const image = new File(['png'], 'cover.png', { type: 'image/png' });
    fireEvent.change(screen.getByLabelText('Upload…'), { target: { files: [image] } });

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('img')).toHaveAttribute('src', '/api/covers/c-2/original');
    const upload = fetchMock.mock.calls.find(([url]) => url.endsWith('/cover/upload'));
    expect(upload?.[1]?.body).toBe(image);
    expect(upload?.[1]?.headers).toMatchObject({ 'Content-Type': 'image/png' });
  });

  it('rejects an older cover and accepts a flagged crop', async () => {
    const flagged = makeEntry({ covers: [OLD, { ...CURRENT, to_check: true }] });
    const { calls } = stubApi(
      {
        'POST /api/entries/e-1/cover/reject': [OLD, CURRENT],
        'POST /api/entries/e-1/cover/accept': CURRENT,
      },
      () => flagged,
    );
    await openCoverTab();

    const rows = within(screen.getByRole('list', { name: 'Cover history' })).getAllByRole(
      'listitem',
    );
    fireEvent.click(within(rows[1] as HTMLElement).getByRole('button', { name: 'Reject' }));
    const accept = screen.getByRole('button', { name: 'Crop is fine' });
    await waitFor(() => {
      expect(accept).toBeEnabled();
    });
    fireEvent.click(accept);

    await waitFor(() => {
      expect(posts(calls).map((call) => [call.path, call.body])).toEqual([
        ['/api/entries/e-1/cover/reject', { cover_id: 'c-0' }],
        ['/api/entries/e-1/cover/accept', { cover_id: 'c-1' }],
      ]);
    });
  });

  it('switches to the title tile without rejecting anything', async () => {
    const { calls } = stubApi({
      'POST /api/entries/e-1/cover/clear': [OLD, { ...CURRENT, current: false }],
    });
    await openCoverTab();

    fireEvent.click(screen.getByRole('button', { name: 'Use title tile' }));

    await waitFor(() => {
      expect(posts(calls).map((call) => call.path)).toEqual(['/api/entries/e-1/cover/clear']);
    });
  });
});
