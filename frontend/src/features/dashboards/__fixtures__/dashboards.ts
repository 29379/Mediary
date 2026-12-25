// Synthetic dashboard API answers for tests.
import type {
  CountsOut,
  DashItem,
  DistributionsOut,
  HallOfFameOut,
  PeriodMode,
  PeriodOut,
  ScatterOut,
  TopByYearOut,
  YearInReviewOut,
} from '../../../shared/api/client.ts';

export function makeItem(overrides: Partial<DashItem> = {}): DashItem {
  const id = overrides.entry_id ?? '00000000-0000-0000-0000-000000000001';
  return {
    entry_id: id,
    session_id: null,
    title: 'Outer Wilds',
    release_year: 2019,
    cover: { thumb: `/thumb/${id}.webp`, tile: `/tile/${id}.webp`, generated: false },
    status: 'finished',
    quality: 5,
    enjoyment: 4.5,
    unsplit: false,
    tier: null,
    period_name: '2025',
    ...overrides,
  };
}

export const OUTER_WILDS = makeItem({ tier: 'all_time' });
export const SEKIRO = makeItem({
  entry_id: '00000000-0000-0000-0000-000000000002',
  title: 'Sekiro',
  quality: 4.5,
  enjoyment: 3,
  tier: 'period',
});
export const NOITA = makeItem({
  entry_id: '00000000-0000-0000-0000-000000000003',
  title: 'Noita <beta>',
  quality: 3,
  enjoyment: 4,
});

export const PERIODS: PeriodOut[] = [
  { id: 'p-child', name: 'Childhood', kind: 'custom', start_date: null, end_date: null },
  { id: 'p-2025', name: '2025', kind: 'yearly', start_date: '2025-01-01', end_date: '2025-12-31' },
  { id: 'p-2026', name: '2026', kind: 'yearly', start_date: '2026-01-01', end_date: '2026-12-31' },
];

const base = (mode: PeriodMode, period: string | null) =>
  ({ medium: 'game', period_mode: mode, period }) as const;

export function countsOut(mode: PeriodMode, period: string | null = null): CountsOut {
  const rows =
    mode === 'played'
      ? [
          {
            key: 'p-2025',
            label: '2025',
            counts: { finished: 12, dropped: 4, in_progress: 0, paused: 0, backlog: 0 },
            total: 16,
          },
          {
            key: 'p-2026',
            label: '2026',
            counts: { finished: 3, dropped: 0, in_progress: 2, paused: 0, backlog: 0 },
            total: 5,
          },
        ]
      : [
          {
            key: '2019',
            label: '2019',
            counts: { finished: 5, dropped: 1, in_progress: 0, paused: 0, backlog: 2 },
            total: 8,
          },
          {
            key: '2023',
            label: '2023',
            counts: { finished: 2, dropped: 0, in_progress: 0, paused: 0, backlog: 1 },
            total: 3,
          },
          {
            key: 'unknown',
            label: 'Unknown release',
            counts: { finished: 0, dropped: 0, in_progress: 0, paused: 0, backlog: 4 },
            total: 4,
          },
        ];
  // Played mode, all periods: the Backlog is counted apart (it has no PERIOD, stage 30).
  const backlog = mode === 'played' && period === null ? 149 : null;
  return { ...base(mode, period), kind: 'counts', rows, backlog };
}

export function distributionsOut(mode: PeriodMode, period: string | null = null): DistributionsOut {
  return {
    ...base(mode, period),
    kind: 'distributions',
    buckets: [0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5].map((stars) => ({
      stars,
      quality: stars === 5 ? 3 : stars === 4 ? 2 : 0,
      enjoyment: stars === 4.5 ? 4 : 0,
    })),
    rated: 5,
    unsplit: 2,
  };
}

export function scatterOut(mode: PeriodMode, period: string | null = null): ScatterOut {
  return {
    ...base(mode, period),
    kind: 'scatter',
    points: [OUTER_WILDS, SEKIRO, NOITA],
    excluded_unsplit: 7,
  };
}

export function hallOfFameOut(mode: PeriodMode, period: string | null = null): HallOfFameOut {
  return {
    ...base(mode, period),
    kind: 'hall-of-fame',
    all_time: [OUTER_WILDS],
    favourites: [SEKIRO],
    favourites_by_period: [
      {
        period_id: 'p-2024',
        period_name: '2024',
        items: [{ ...SEKIRO, period_name: '2024' }],
        used: 1,
        cap: 4,
        n: 16,
        over_cap: false,
      },
      {
        period_id: 'p-2025',
        period_name: '2025',
        items: [
          { ...OUTER_WILDS, period_name: '2025' },
          { ...NOITA, tier: 'period', period_name: '2025' },
        ],
        used: 2,
        cap: 1,
        n: 3,
        over_cap: true,
      },
    ],
  };
}

export function topByYearOut(mode: PeriodMode, period: string | null = null): TopByYearOut {
  return {
    ...base(mode, period),
    kind: 'top-by-year',
    n: 5,
    quality_share: 0.5,
    years: [
      { year: 2019, items: [OUTER_WILDS, SEKIRO, NOITA] },
      {
        year: 2023,
        items: [makeItem({ entry_id: 'e-2023', title: 'Baldur’s Gate 3', release_year: 2023 })],
      },
    ],
  };
}

export const WIDGETS = {
  counts: countsOut,
  distributions: distributionsOut,
  scatter: scatterOut,
  'hall-of-fame': hallOfFameOut,
  'top-by-year': topByYearOut,
} as const;

export const YEAR_IN_REVIEW: YearInReviewOut = {
  medium: 'game',
  period: { id: 'p-2025', name: '2025', start_date: '2025-01-01', end_date: '2025-12-31' },
  counts: { finished: 12, dropped: 4, in_progress: 0, paused: 0, backlog: 0 },
  finished: [OUTER_WILDS, SEKIRO],
  hours: { total: 475.5, sessions: 16, unknown: 4 },
  favourites: [SEKIRO],
  best: [OUTER_WILDS],
  worst: [NOITA],
  gaps: [SEKIRO],
};
