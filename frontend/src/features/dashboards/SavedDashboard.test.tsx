import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, describe, expect, it } from 'vitest';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { PeriodMode, SavedDashboard, WidgetKind } from '../../shared/api/client.ts';
import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import { DashboardPage } from './DashboardPage.tsx';
import { PERIODS, WIDGETS } from './__fixtures__/dashboards.ts';

const MINE: SavedDashboard = {
  id: 'd-1',
  name: 'Mine',
  position: 1,
  widgets: [
    { kind: 'counts', medium: 'game', platform_id: null, title: 'All games', width: 'full' },
    { kind: 'distributions', medium: 'film', platform_id: null, title: null, width: 'half' },
    {
      kind: 'scatter',
      medium: 'game',
      platform_id: 'pl-switch',
      title: 'Switch scatter',
      width: 'half',
    },
  ],
};

function widgetRoute(call: FakeCall) {
  const kind = call.path.split('/').at(-1) as WidgetKind;
  const query = new URLSearchParams(call.search);
  return WIDGETS[kind]((query.get('period_mode') ?? 'played') as PeriodMode, query.get('period'));
}

function setup(path = '/dashboards?d=d-1') {
  let saved: SavedDashboard[] = [MINE];
  const api = fakeApi({
    'GET /api/periods': PERIODS,
    'GET /api/platforms': [
      {
        id: 'pl-switch',
        name: 'Switch',
        kind: 'platform',
        media: ['game'],
        format: 'physical',
        drm_free: false,
        hardware_state: null,
        copies: 0,
        sessions: 0,
        want_lines: 0,
        shopping_items: 0,
      },
    ],
    'GET /api/dashboards/saved': () => saved,
    'POST /api/dashboards/saved': (call: FakeCall) => {
      const made = { id: 'd-new', position: 2, ...(call.body as object) } as SavedDashboard;
      saved = [...saved, made];
      return made;
    },
    'PUT /api/dashboards/saved/*': (call: FakeCall) => {
      const next = { ...MINE, ...(call.body as object) } as SavedDashboard;
      saved = [next];
      return next;
    },
    'GET /api/dashboards/widgets/*': widgetRoute,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/dashboards" element={<DashboardPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return api;
}

const widgetCalls = (calls: readonly FakeCall[]) =>
  calls.filter((c) => c.path.startsWith('/api/dashboards/widgets/'));

describe('named dashboards', () => {
  afterEach(() => {
    stubViewport(1280);
  });

  it('shows the saved widgets in order with their widths, medium and platform', async () => {
    stubViewport(1280);
    const { calls } = setup();
    const counts = await screen.findByRole('region', { name: 'All games' });
    expect(counts.className).toContain('dash-card-wide');
    const dist = await screen.findByRole('region', { name: 'Rating distributions · Movies' });
    expect(dist.className).not.toContain('dash-card-wide');
    const regions = screen.getAllByRole('region').map((r) => r.getAttribute('aria-label'));
    expect(regions.slice(0, 3)).toEqual([
      'All games',
      'Rating distributions · Movies',
      'Switch scatter',
    ]);
    await waitFor(() => {
      const scatter = widgetCalls(calls).filter((c) => c.path.endsWith('/scatter'));
      expect(scatter.map((c) => new URLSearchParams(c.search).get('platform_id'))).toEqual([
        'pl-switch',
      ]);
    });
    expect(
      new URLSearchParams(
        widgetCalls(calls).find((c) => c.path.endsWith('/distributions'))?.search,
      ).get('medium'),
    ).toBe('film');
  });

  it('applies the one period picker to every widget', async () => {
    stubViewport(1280);
    const { calls } = setup();
    await screen.findByRole('region', { name: 'All games' });
    fireEvent.change(await screen.findByRole('combobox', { name: 'Period' }), {
      target: { value: 'p-2025' },
    });
    await waitFor(() => {
      const scoped = widgetCalls(calls).filter(
        (c) => new URLSearchParams(c.search).get('period') === 'p-2025',
      );
      expect(new Set(scoped.map((c) => c.path.split('/').at(-1)))).toEqual(
        new Set(['counts', 'distributions', 'scatter']),
      );
    });
  });

  it('edits: moves a widget, adds one and saves the whole list', async () => {
    stubViewport(1280);
    const { calls } = setup();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }));
    const editor = screen.getByRole('region', { name: 'Edit dashboard' });
    fireEvent.click(within(editor).getByRole('button', { name: 'Move Switch scatter up' }));
    fireEvent.change(within(editor).getByRole('combobox', { name: 'Widget kind' }), {
      target: { value: 'hall-of-fame' },
    });
    fireEvent.change(within(editor).getByRole('textbox', { name: 'Widget title' }), {
      target: { value: 'Fame' },
    });
    fireEvent.click(within(editor).getByRole('button', { name: 'Add widget' }));
    fireEvent.click(within(editor).getByRole('button', { name: 'Save' }));
    await waitFor(() => {
      const put = calls.find((c) => c.method === 'PUT');
      const body = put?.body as { widgets: { title: string | null; kind: string }[] } | undefined;
      expect(body?.widgets.map((w) => w.title ?? w.kind)).toEqual([
        'All games',
        'Switch scatter',
        'distributions',
        'Fame',
      ]);
    });
  });

  it('copies the preset into a named dashboard with the 5 preset widgets', async () => {
    stubViewport(1280);
    const { calls } = setup('/dashboards');
    fireEvent.click(await screen.findByRole('button', { name: 'Copy to a new dashboard' }));
    await waitFor(() => {
      const post = calls.find((c) => c.method === 'POST');
      const body = post?.body as { name: string; widgets: { kind: string }[] } | undefined;
      expect(body?.name).toBe('Games preset');
      expect(body?.widgets.map((w) => w.kind)).toEqual([
        'counts',
        'distributions',
        'scatter',
        'hall-of-fame',
        'top-by-year',
      ]);
    });
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: 'Dashboard' })).toHaveValue('d-new');
    });
  });

  it('is read-only and full width on the phone', async () => {
    stubViewport(400);
    setup();
    const dist = await screen.findByRole('region', { name: 'Rating distributions · Movies' });
    expect(dist.className).toContain('dash-card-wide');
    expect(screen.queryByRole('button', { name: 'Edit' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull();
  });
});
