import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes, useParams } from 'react-router';
import { afterEach, describe, expect, it } from 'vitest';

import { echarts } from '../../shared/charts/echarts.ts';

import { fakeApi, type FakeCall } from '../../shared/api/__fixtures__/fakeApi.ts';
import type { PeriodMode, WidgetKind } from '../../shared/api/client.ts';
import { DashboardPage } from './DashboardPage.tsx';
import { widgetKey } from './dashboardsApi.ts';
import { DASHBOARD_MEDIUM_KEY } from './medium.ts';
import { PERIODS, SEKIRO, WIDGETS, YEAR_IN_REVIEW } from './__fixtures__/dashboards.ts';
import { YearInReviewPage } from './YearInReviewPage.tsx';

function EntryStub() {
  return <p>entry page {useParams().entryId}</p>;
}

function widgetRoute(call: FakeCall) {
  const kind = call.path.split('/').at(-1) as WidgetKind;
  const query = new URLSearchParams(call.search);
  const mode = (query.get('period_mode') ?? 'played') as PeriodMode;
  return WIDGETS[kind](mode, query.get('period'));
}

function setup(path = '/dashboards') {
  const api = fakeApi({
    'GET /api/periods': PERIODS,
    'GET /api/dashboards/widgets/*': widgetRoute,
    'GET /api/dashboards/year-in-review/*': YEAR_IN_REVIEW,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/dashboards" element={<DashboardPage />} />
          <Route path="/dashboards/year-in-review/:period?" element={<YearInReviewPage />} />
          <Route path="/entries/:entryId" element={<EntryStub />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...api, client };
}

const widget = (name: string) => screen.findByRole('region', { name });

describe('DashboardPage', () => {
  it('renders every preset widget from the API data', async () => {
    setup();

    const counts = await widget('Sessions per period');
    expect(await within(counts).findByRole('img', { name: /Counts per period/ })).toBeVisible();
    const countsTable = within(counts).getByRole('table');
    expect(within(countsTable).getByRole('row', { name: /2026 3 0 2 5/ })).toBeTruthy();
    expect(within(counts).getByText(/Backlog: 149 not played yet/)).toBeVisible();

    const distributions = await widget('Rating distributions');
    expect(await within(distributions).findByText(/5 rated · 2 unsplit/)).toBeVisible();
    expect(within(distributions).getByRole('img', { name: /rating distributions/ })).toBeTruthy();

    const scatter = await widget('Quality vs enjoyment');
    expect(await within(scatter).findByText(/7 unsplit left out/)).toBeVisible();
    expect(within(scatter).getByRole('cell', { name: 'Noita <beta> (2019)' })).toBeTruthy();

    const hof = await widget('Hall of fame');
    const allTime = await within(hof).findAllByRole('link', { name: /Outer Wilds/ });
    expect(allTime[0]).toHaveAttribute(
      'href',
      `/entries/${'00000000-0000-0000-0000-000000000001'}`,
    );
    expect(within(hof).getByText('Sekiro')).toBeTruthy();
    // S9.1: favourites grouped by period, oldest first; the 🏆 entry counts in its year.
    const periods = within(hof).getAllByRole('region', { name: /^Favourites / });
    expect(periods.map((p) => p.getAttribute('aria-label'))).toEqual([
      'Favourites 2024',
      'Favourites 2025',
    ]);
    expect(within(periods[1] as HTMLElement).getByText('Outer Wilds')).toBeTruthy();
    expect(within(periods[1] as HTMLElement).getByText('Noita <beta>')).toBeTruthy();
    // S17.8 (round 2): each period starts open and folds on its heading.
    const fold = (periods[0] as HTMLElement).querySelector('details');
    expect(fold).toHaveAttribute('open');
    fireEvent.click(within(periods[0] as HTMLElement).getByText(/2024 ·/));
    expect(fold).not.toHaveAttribute('open');

    const top = await widget('Top per release year');
    const headings = await within(top).findAllByRole('heading', { level: 3 });
    expect(headings.map((h) => h.textContent)).toEqual(['2023', '2019']);
    expect(within(top).getAllByText('Noita <beta>')).toHaveLength(1);
  });

  it('opens the entry when a scatter point is clicked', async () => {
    setup();
    const scatter = await widget('Quality vs enjoyment');
    const chart = await within(scatter).findByRole('img', { name: /scatter/ });
    const dom = chart.firstElementChild as HTMLElement;
    // The chart binds its handlers after an async init, so click until the entry opens.
    await waitFor(() => {
      echarts
        .getInstanceByDom(dom)
        ?.trigger('click', { componentType: 'series', dataIndex: 1 } as never);
      expect(screen.getByText(`entry page ${SEKIRO.entry_id}`)).toBeVisible();
    });
  });

  it('switches to release years: new query keys and a year selector', async () => {
    const { calls, client } = setup();
    await widget('Sessions per period');
    const played = { medium: 'game', mode: 'played', period: null } as const;
    await waitFor(() => {
      expect(client.getQueryData(widgetKey('scatter', played))).toBeDefined();
    });

    fireEvent.click(screen.getByRole('radio', { name: 'Release year' }));

    expect(await widget('Entries per release year')).toBeTruthy();
    const release = { medium: 'game', mode: 'release', period: null } as const;
    await waitFor(() => {
      expect(client.getQueryData(widgetKey('scatter', release))).toBeDefined();
    });
    expect(
      calls.some(
        (c) =>
          c.path.endsWith('/scatter') &&
          new URLSearchParams(c.search).get('period_mode') === 'release',
      ),
    ).toBe(true);

    const select = screen.getByRole('combobox', { name: 'Release year' });
    await within(select).findByRole('option', { name: '2019' });
    fireEvent.change(select, { target: { value: '2019' } });
    await waitFor(() => {
      expect(
        client.getQueryData(widgetKey('counts', { ...release, period: '2019' })),
      ).toBeDefined();
    });
    expect(screen.queryByRole('link', { name: /Year in review/ })).toBeNull();
  });

  it('picks a played period and links to its year in review', async () => {
    const { calls } = setup();
    const select = await screen.findByRole('combobox', { name: 'Period' });
    await within(select).findByRole('option', { name: 'Childhood' });
    fireEvent.change(select, { target: { value: 'p-2025' } });

    await waitFor(() => {
      expect(calls.some((c) => new URLSearchParams(c.search).get('period') === 'p-2025')).toBe(
        true,
      );
    });
    fireEvent.click(screen.getByRole('link', { name: /Year in review/ }));

    expect(await screen.findByRole('heading', { name: 'Year in review: 2025' })).toBeVisible();
  });
});

describe('YearInReviewPage', () => {
  it('shows the counts, hours and the item lists of the period', async () => {
    const { calls } = setup('/dashboards/year-in-review/p-2025');

    expect(await screen.findByRole('heading', { name: 'Year in review: 2025' })).toBeVisible();
    expect(calls.some((c) => c.path === '/api/dashboards/year-in-review/p-2025')).toBe(true);
    expect(screen.getByText('Finished').nextSibling).toHaveTextContent('12');
    expect(screen.getByText('475.5')).toBeVisible();
    expect(screen.getByText(/16 sessions · 4 without hours/)).toBeVisible();

    const gaps = screen.getByRole('region', { name: 'Biggest quality vs enjoyment gaps' });
    expect(within(gaps).getByText(/-1.5★ enjoyment/)).toBeVisible();
    const worst = screen.getByRole('region', { name: 'Worst rated' });
    expect(within(worst).getByRole('link', { name: /Noita/ })).toBeTruthy();
    expect(screen.getByRole('region', { name: 'Finished (2)' })).toBeTruthy();
  });

  it('opens the newest period when none is given, and switches periods', async () => {
    const { calls } = setup('/dashboards/year-in-review');
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/api/dashboards/year-in-review/p-2026')).toBe(true);
    });
    fireEvent.change(await screen.findByRole('combobox', { name: 'Period' }), {
      target: { value: 'p-child' },
    });
    await waitFor(() => {
      expect(calls.some((c) => c.path === '/api/dashboards/year-in-review/p-child')).toBe(true);
    });
  });
});

describe('dashboard medium picker (stage 26)', () => {
  afterEach(() => {
    window.localStorage.removeItem(DASHBOARD_MEDIUM_KEY);
  });

  it('switches every widget to films and remembers the choice', async () => {
    const { calls } = setup();
    const picker = await screen.findByRole('combobox', { name: 'Medium' });
    expect(
      within(picker)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['Games', 'Books', 'Movies', 'TV', 'Albums']);
    expect(picker).toHaveValue('game');

    fireEvent.change(picker, { target: { value: 'film' } });

    await waitFor(() => {
      const film = calls.filter((c) => new URLSearchParams(c.search).get('medium') === 'film');
      expect(new Set(film.map((c) => c.path.split('/').at(-1)))).toEqual(
        new Set(['counts', 'distributions', 'scatter', 'hall-of-fame', 'top-by-year']),
      );
    });
    expect(window.localStorage.getItem(DASHBOARD_MEDIUM_KEY)).toBe('film');
  });

  it('year in review asks for the remembered medium', async () => {
    window.localStorage.setItem(DASHBOARD_MEDIUM_KEY, 'film');
    const { calls } = setup('/dashboards/year-in-review/p-2025');

    await waitFor(() => {
      const review = calls.find((c) => c.path === '/api/dashboards/year-in-review/p-2025');
      expect(new URLSearchParams(review?.search).get('medium')).toBe('film');
    });
    expect(screen.getByRole('combobox', { name: 'Medium' })).toHaveValue('film');
  });

  it('shows ❤️ used / cap per period, red when over cap (stage 45)', async () => {
    setup();
    const hof = await widget('Hall of fame');
    const periods = await within(hof).findAllByRole('region', { name: /^Favourites / });
    const within2024 = within(periods[0] as HTMLElement).getByText(/❤️ 1 \/ 4/);
    expect(within2024).toHaveAttribute('title', '16 played → 4 slots');
    expect(within2024).not.toHaveClass('over-cap');
    const over = within(periods[1] as HTMLElement).getByText(/❤️ 2 \/ 1 · over cap/);
    expect(over).toHaveClass('over-cap');
    expect(over).toHaveAttribute('title', '3 played → 1 slot');
  });

  it('ranks top per year by the slider share, remembered per medium (stage 45)', async () => {
    const { calls } = setup();
    const top = await widget('Top per release year');
    const slider = await within(top).findByRole('slider', { name: 'Quality share of the ranking' });
    expect(slider).toHaveValue('0.5');
    const shareOf = () =>
      calls
        .filter((c) => c.path.endsWith('/top-by-year'))
        .map((c) => new URLSearchParams(c.search).get('quality_share'));
    expect(shareOf()).toEqual(['0.5']);

    fireEvent.change(slider, { target: { value: '0.8' } });

    await waitFor(() => {
      expect(shareOf()).toEqual(['0.5', '0.8']);
    });
    expect(within(top).getByText('Quality 80 % · Enjoyment 20 %')).toBeVisible();
    expect(window.localStorage.getItem('mediary.dashboards.top-share.game')).toBe('0.8');
    expect(window.localStorage.getItem('mediary.dashboards.top-share.film')).toBeNull();
  });
});

describe('widgetKey (stage 45)', () => {
  it('includes the top-by-year share', () => {
    const scope = { medium: 'game', mode: 'played', period: null } as const;
    expect(widgetKey('top-by-year', { ...scope, qualityShare: 0.3 })).not.toEqual(
      widgetKey('top-by-year', { ...scope, qualityShare: 0.7 }),
    );
    expect(widgetKey('counts', scope)).toEqual(widgetKey('counts', { ...scope }));
  });
});
