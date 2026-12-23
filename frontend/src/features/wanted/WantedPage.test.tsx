import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { WantedOut } from '../../shared/api/client.ts';
import { WANTED_KEY, refreshLibraryData } from '../../shared/api/queryKeys.ts';
import { PLATFORMS, makePlatform } from '../entry/__fixtures__/entry.ts';
import { makeItem } from '../shopping/__fixtures__/shopping.ts';
import { WantedPage } from './WantedPage.tsx';

const SHOPPING_ITEM = makeItem({ id: 'i-1', label: 'Elden Ring' });

function row(overrides: Partial<WantedOut> & { line_id: string; title: string }): WantedOut {
  return {
    entry_id: `e-${overrides.line_id}`,
    medium: 'game',
    release_year: 2022,
    cover: { thumb: '/thumb.webp', tile: '/tile.webp', generated: false },
    platform_id: 'pl-pc',
    platform_name: 'PC',
    platform_kind: 'platform',
    format: 'physical',
    drm_free: false,
    priority: null,
    ...overrides,
  };
}

const PS5 = row({ line_id: 'w-1', title: 'Elden Ring', priority: 2, platform_name: 'PS5' });
const GOG = row({
  line_id: 'w-2',
  title: 'Elden Ring',
  priority: 2,
  platform_id: 'pl-gog',
  platform_name: 'GOG',
  platform_kind: 'store',
  format: 'digital',
  drm_free: true,
});

/** The fake server filters by DRM-free like the real one. */
function answer(lines: WantedOut[]) {
  return (call: FakeCall) => {
    const drm = new URLSearchParams(call.search).get('drm_free');
    return drm === null ? lines : lines.filter((line) => String(line.drm_free) === drm);
  };
}

function renderPage(client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <WantedPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

function shownLines() {
  const table = screen.getByRole('table', { name: 'Want lines' });
  return within(table)
    .getAllByRole('row')
    .slice(1)
    .map((tr) =>
      within(tr)
        .getAllByRole('cell')
        .slice(1, 4)
        .map((cell) => cell.textContent),
    );
}

describe('WantedPage (stage 31)', () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it('lists every want line and filters by DRM-free (acceptance 1)', async () => {
    const { calls } = fakeApi({
      'GET /api/wanted': answer([GOG, PS5]),
      'GET /api/platforms': PLATFORMS,
    });
    renderPage();
    await screen.findByRole('table', { name: 'Want lines' });
    expect(shownLines()).toEqual([
      ['Elden Ring (2022)', 'GOG', 'Digital'],
      ['Elden Ring (2022)', 'PS5', 'Physical'],
    ]);
    expect(screen.getAllByRole('link', { name: 'Elden Ring' })[0]).toHaveAttribute(
      'href',
      '/entries/e-w-2',
    );

    fireEvent.change(screen.getByRole('combobox', { name: 'DRM' }), {
      target: { value: 'drm_free' },
    });
    await waitFor(() => {
      expect(shownLines()).toEqual([['Elden Ring (2022)', 'GOG', 'Digital']]);
    });
    expect(calls.at(-1)?.search).toContain('drm_free=true');
    // Hardware is not a want-line platform, so the platform filter leaves it out.
    expect(screen.queryByRole('option', { name: 'DualSense' })).not.toBeInTheDocument();
  });

  it('sends the filters and the sort, and remembers the sort', async () => {
    const { calls } = fakeApi({ 'GET /api/wanted': [PS5], 'GET /api/platforms': PLATFORMS });
    renderPage();
    await screen.findByRole('table', { name: 'Want lines' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Platform' }), {
      target: { value: 'pl-pc' },
    });
    fireEvent.change(screen.getByRole('combobox', { name: 'Format' }), {
      target: { value: 'physical' },
    });
    fireEvent.click(screen.getByRole('radio', { name: 'Title' }));
    await waitFor(() => {
      const search = new URLSearchParams(calls.at(-1)?.search);
      expect(Object.fromEntries(search)).toEqual({
        platform_id: 'pl-pc',
        format: 'physical',
        sort: 'title',
      });
    });
    expect(window.localStorage.getItem('mediary.wanted.sort')).toBe('title');
  });

  it('refetches when an entry write refreshes the library data (acceptance 4)', async () => {
    let lines = [PS5];
    fakeApi({ 'GET /api/wanted': () => lines, 'GET /api/platforms': PLATFORMS });
    const client = renderPage();
    await screen.findByRole('table', { name: 'Want lines' });
    lines = [PS5, GOG];
    await refreshLibraryData(client);
    await waitFor(() => {
      expect(shownLines()).toHaveLength(2);
    });
    expect(client.getQueryCache().findAll({ queryKey: [WANTED_KEY] })).not.toHaveLength(0);
  });

  it('says when nothing is wanted, and lists wanted hardware apart', async () => {
    fakeApi({
      'GET /api/wanted': [],
      'GET /api/platforms': [
        ...PLATFORMS,
        makePlatform({
          id: 'pl-oled',
          name: 'Switch OLED',
          kind: 'hardware',
          hardware_state: 'wanted',
        }),
      ],
    });
    renderPage();
    expect(await screen.findByText(/Nothing wanted here/)).toBeInTheDocument();
    const hardware = await screen.findByRole('region', { name: 'Hardware' });
    expect(within(hardware).getByText('Switch OLED')).toBeInTheDocument();
    expect(within(hardware).queryByText('DualSense')).not.toBeInTheDocument(); // owned
  });

  it('adds a want line to the shopping list, and links to it once it is there (stage 32)', async () => {
    const listed = { shops: [], items: [{ ...SHOPPING_ITEM, want_line_id: 'w-2' }] };
    const { calls } = fakeApi({
      'GET /api/wanted': [GOG, PS5],
      'GET /api/platforms': PLATFORMS,
      'GET /api/shopping': listed,
      'POST /api/shopping/items': listed,
    });
    renderPage();
    expect(await screen.findByRole('link', { name: 'On the shopping list' })).toHaveAttribute(
      'href',
      '/shopping',
    );
    fireEvent.click(
      screen.getByRole('button', { name: 'Add Elden Ring (PS5) to the shopping list' }),
    );
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ want_line_id: 'w-1' });
    });
    expect(screen.getByRole('link', { name: 'Shopping list →' })).toHaveAttribute(
      'href',
      '/shopping',
    );
  });
});
