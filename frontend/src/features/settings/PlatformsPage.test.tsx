import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import { PLATFORMS, makePlatform } from '../entry/__fixtures__/entry.ts';
import { PlatformsPage } from './PlatformsPage.tsx';

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(['library', 'game'], { groups: [] });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <PlatformsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

describe('PlatformsPage (stage 31)', () => {
  it('lists platforms by kind and edits a store', async () => {
    const { calls } = fakeApi({
      'GET /api/platforms': PLATFORMS,
      'PATCH /api/platforms/*': (call) => ({ ...PLATFORMS[3], ...(call.body as object) }),
    });
    const client = renderPage();
    const stores = await screen.findByRole('region', { name: 'Stores' });
    expect(screen.getByRole('region', { name: 'Hardware' })).toBeInTheDocument();
    fireEvent.click(within(stores).getByRole('checkbox', { name: 'DRM-free' }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')).toMatchObject({
        path: '/api/platforms/pl-gog',
        body: { drm_free: false },
      });
    });
    // A platform write refreshes the library data too (names show everywhere).
    await waitFor(() => {
      expect(client.getQueryState(['library', 'game'])?.isInvalidated).toBe(true);
    });
  });

  it('adds a platform and deletes an unused one; one in use cannot be deleted', async () => {
    const used = makePlatform({ id: 'pl-ps5', name: 'PS5', media: ['game'], sessions: 2 });
    const { calls } = fakeApi({
      'GET /api/platforms': [...PLATFORMS, used],
      'POST /api/platforms': makePlatform({ id: 'pl-new', name: 'Wii U' }),
      'DELETE /api/platforms/*': () => new Response(null, { status: 204 }),
    });
    renderPage();
    const platforms = await screen.findByRole('region', { name: 'Platforms' });
    const ps5Row = within(platforms).getByRole('textbox', { name: 'Name of PS5' }).closest('tr');
    const pcRow = within(platforms).getByRole('textbox', { name: 'Name of PC' }).closest('tr');
    if (!ps5Row || !pcRow) {
      throw new Error('rows missing');
    }
    const blocked = within(ps5Row).getByRole('button', { name: 'Delete' });
    expect(blocked).toBeDisabled();
    expect(blocked).toHaveAttribute('title', expect.stringMatching(/^In use \(2 sessions\)/));

    fireEvent.change(screen.getByRole('textbox', { name: 'New platform name' }), {
      target: { value: ' Wii U ' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Add' }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
        name: 'Wii U',
        kind: 'platform',
        media: [],
        format: 'physical',
        drm_free: false,
      });
    });
    fireEvent.click(within(pcRow).getByRole('button', { name: 'Delete' }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'DELETE')?.path).toBe('/api/platforms/pl-pc');
    });
  });

  it('shows a refused write as an error', async () => {
    fakeApi({
      'GET /api/platforms': PLATFORMS,
      'POST /api/platforms': () =>
        Response.json({ detail: 'a platform named PC already exists' }, { status: 409 }),
    });
    renderPage();
    await screen.findByRole('region', { name: 'Platforms' });
    fireEvent.change(screen.getByRole('textbox', { name: 'New platform name' }), {
      target: { value: 'pc' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Add' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('already exists');
  });

  it('adds a format with the format it implies (no 422 for a missing format)', async () => {
    const { calls } = fakeApi({
      'GET /api/platforms': PLATFORMS,
      'POST /api/platforms': makePlatform({ id: 'pl-uhd', name: 'UHD', kind: 'format' }),
    });
    renderPage();
    await screen.findByRole('region', { name: 'Platforms' });
    fireEvent.change(screen.getByRole('textbox', { name: 'New platform name' }), {
      target: { value: 'UHD' },
    });
    fireEvent.change(screen.getByRole('combobox', { name: 'New platform kind' }), {
      target: { value: 'format' },
    });
    fireEvent.change(screen.getByRole('combobox', { name: 'New platform format' }), {
      target: { value: 'digital' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Add' }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
        name: 'UHD',
        kind: 'format',
        format: 'digital',
      });
    });
  });
});
