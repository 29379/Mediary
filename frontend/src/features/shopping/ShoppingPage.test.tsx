import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import { SHOPPING_KEY } from '../../shared/api/queryKeys.ts';
import { PLATFORMS, makePlatform } from '../entry/__fixtures__/entry.ts';
import type { WantedOut } from '../../shared/api/client.ts';
import { SHOPPING, makeItem } from './__fixtures__/shopping.ts';
import { ShoppingPage } from './ShoppingPage.tsx';

const CONSOLE = makePlatform({
  id: 'pl-ds',
  name: 'Nintendo DS Lite',
  kind: 'hardware',
  hardware_state: 'wanted',
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ShoppingPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return client;
}

describe('ShoppingPage (stage 32)', () => {
  it('shows each shop budget, what is to buy and what is left', async () => {
    fakeApi({ 'GET /api/shopping': SHOPPING, 'GET /api/platforms': PLATFORMS });
    renderPage();
    const shops = await screen.findByRole('region', { name: 'Shops' });
    const cex = within(shops).getByRole('rowheader', { name: 'CEX' }).closest('tr');
    const net = within(shops).getByRole('rowheader', { name: 'NET' }).closest('tr');
    if (!cex || !net) {
      throw new Error('rows missing');
    }
    expect(within(cex).getByRole('textbox', { name: 'Budget of CEX' })).toHaveValue('800');
    expect(cex).toHaveTextContent('300');
    expect(cex).toHaveTextContent('500');
    const over = within(net).getByText('-50');
    expect(over).toHaveClass('remaining-over');
  });

  it('toggles a buy mark, edits a budget and adds an offer, refreshing the list', async () => {
    const { calls } = fakeApi({
      'GET /api/shopping': SHOPPING,
      'GET /api/platforms': PLATFORMS,
      'PATCH /api/shopping/offers/*': SHOPPING,
      'PATCH /api/shopping/shops/*': SHOPPING,
      'POST /api/shopping/items/*/offers': SHOPPING,
    });
    const client = renderPage();
    const items = await screen.findByRole('region', { name: 'Items' });
    const okami = within(items).getByRole('rowheader', { name: /Okami/ }).closest('tr');
    if (!okami) {
      throw new Error('row missing');
    }
    const buys = within(okami).getAllByRole('checkbox', { name: 'Buy' });
    expect(buys.map((box) => (box as HTMLInputElement).checked)).toEqual([true, false, true]);
    fireEvent.click(buys[1] as HTMLElement);
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')).toMatchObject({
        path: '/api/shopping/offers/o-2',
        body: { buy: true },
      });
    });
    // Hardware items count as a PLATFORM use, so the (shown) platforms refetch.
    await waitFor(() => {
      expect(calls.filter((c) => c.path === '/api/platforms')).toHaveLength(2);
    });

    const budget = screen.getByRole('textbox', { name: 'Budget of NET' });
    fireEvent.change(budget, { target: { value: '450,50' } });
    fireEvent.blur(budget);
    await waitFor(() => {
      expect(calls.find((c) => c.path === '/api/shopping/shops/s-net')?.body).toEqual({
        budget: 45050,
      });
    });

    fireEvent.change(within(okami).getByRole('combobox', { name: 'Shop for Okami' }), {
      target: { value: 's-net' },
    });
    fireEvent.change(within(okami).getByRole('textbox', { name: 'Price for Okami' }), {
      target: { value: '120' },
    });
    fireEvent.click(within(okami).getByRole('button', { name: 'Add offer' }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST')).toMatchObject({
        path: '/api/shopping/items/i-okami/offers',
        body: { shop_id: 's-net', price: 12000, buy: false },
      });
    });
    expect(client.getQueryData([SHOPPING_KEY])).toEqual(SHOPPING);
  });

  it('adds wanted hardware that is not on the list yet, and shows a refusal', async () => {
    const { calls } = fakeApi({
      'GET /api/shopping': SHOPPING,
      'GET /api/platforms': [
        ...PLATFORMS,
        CONSOLE,
        makePlatform({
          id: 'pl-ps2fat',
          name: 'PS2 FAT',
          kind: 'hardware',
          hardware_state: 'wanted',
        }),
      ],
      'POST /api/shopping/items': () =>
        Response.json({ detail: 'that is already on the shopping list' }, { status: 409 }),
    });
    renderPage();
    const picker = await screen.findByRole('combobox', { name: 'Add wanted hardware' });
    const options = within(picker)
      .getAllByRole('option')
      .map((option) => option.textContent);
    expect(options).toEqual(['Add wanted hardware…', 'Nintendo DS Lite']);
    fireEvent.change(picker, { target: { value: 'pl-ds' } });
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST')?.body).toEqual({ platform_id: 'pl-ds' });
    });
    expect(await screen.findByRole('alert')).toHaveTextContent('already on the shopping list');
  });

  it('links an unlinked item to a want line not on the list yet (K.24, beta round)', async () => {
    const line = (id: string, title: string, year: number): WantedOut => ({
      line_id: id,
      entry_id: `e-${id}`,
      title,
      medium: 'game',
      release_year: year,
      cover: { thumb: '/t.webp', tile: '/t.webp', generated: false },
      platform_id: 'pl-ps4',
      platform_name: 'PS4',
      platform_kind: 'platform',
      format: 'physical',
      drm_free: false,
      priority: null,
    });
    const listing = {
      ...SHOPPING,
      items: [...SHOPPING.items, makeItem({ id: 'i-gow', label: 'God of War' })],
    };
    const { calls } = fakeApi({
      'GET /api/shopping': listing,
      'GET /api/platforms': PLATFORMS,
      'GET /api/wanted': [
        line('w-1', 'Okami', 2006),
        line('w-9', 'God of War', 2018),
        line('w-8', 'God of War', 2005),
      ],
      'PATCH /api/shopping/items/*': listing,
    });
    renderPage();

    const picker = await screen.findByRole('combobox', { name: 'Link God of War to a want line' });
    await waitFor(() => {
      expect(
        within(picker)
          .getAllByRole('option')
          .map((o) => o.textContent),
      ).toEqual([
        'Link to…',
        'God of War (2005) · PS4',
        'God of War (2018) · PS4', // Okami's line is on the list already
      ]);
    });
    fireEvent.change(picker, { target: { value: 'w-9' } });

    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ want_line_id: 'w-9' });
    });
    expect(screen.queryByRole('combobox', { name: /Link Okami/ })).toBeNull();
  });
});
