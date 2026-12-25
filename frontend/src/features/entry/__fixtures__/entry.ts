// Synthetic entry data shaped by the generated schema types.
import type {
  EntryOut,
  HofItemOut,
  HofOut,
  PeriodOut,
  PlatformOut,
  SessionOut,
} from '../../../shared/api/client.ts';

export const PERIOD_2023: PeriodOut = {
  id: 'p-2023',
  name: '2023',
  kind: 'yearly',
  start_date: '2023-01-01',
  end_date: '2023-12-31',
};

export const PERIODS: PeriodOut[] = [
  { id: 'p-child', name: 'Childhood', kind: 'custom', start_date: null, end_date: null },
  PERIOD_2023,
];

export function makePlatform(overrides: Partial<PlatformOut> & { id: string; name: string }) {
  const platform: PlatformOut = {
    kind: 'platform',
    media: [],
    format: null,
    drm_free: false,
    hardware_state: null,
    copies: 0,
    sessions: 0,
    want_lines: 0,
    shopping_items: 0,
    ...overrides,
  };
  return platform;
}

export const PLATFORMS: PlatformOut[] = [
  makePlatform({ id: 'pl-any', name: 'Any platform', kind: 'any' }),
  makePlatform({ id: 'pl-pc', name: 'PC', media: ['game'], format: 'physical' }),
  makePlatform({ id: 'pl-switch', name: 'Switch', media: ['game'], format: 'physical' }),
  makePlatform({
    id: 'pl-bluray',
    name: 'Blu-ray',
    kind: 'format',
    media: ['film', 'tv'],
    format: 'physical',
  }),
  makePlatform({
    id: 'pl-gog',
    name: 'GOG',
    kind: 'store',
    media: ['game'],
    format: 'digital',
    drm_free: true,
  }),
  makePlatform({ id: 'pl-pad', name: 'DualSense', kind: 'hardware', hardware_state: 'owned' }),
];

export function makeSession(overrides: Partial<SessionOut> = {}): SessionOut {
  return {
    id: 's-1',
    sequence: 0,
    status: 'finished',
    start_date: '2023-03-01',
    start_precision: 'month',
    finish_date: '2023-03-20',
    finish_precision: 'day',
    period_id: PERIOD_2023.id,
    period_name: PERIOD_2023.name,
    quality: 4,
    enjoyment: 4.5,
    unsplit: false,
    progress: null,
    note: 'Loved the ending.',
    platform_id: 'pl-pc',
    platform_name: 'PC',
    imported_scores: [],
    favourite_in: [],
    ...overrides,
  };
}

export function makeEntry(overrides: Partial<EntryOut> = {}): EntryOut {
  return {
    id: 'e-1',
    work: {
      id: 'w-1',
      medium: 'game',
      title: 'Outer Wilds',
      original_title: 'Outer Wilds',
      polish_title: null,
      release_date: '2019-05-28',
      release_precision: 'day',
      length: 22,
      length_unit: 'hours',
      progress_unit: 'hours',
      progress_total: null,
      details: { developers: ['Mobius Digital'] },
      creators: ['Mobius Digital'],
      creator_detail: 'developers',
      external_ids: [
        { source: 'steam', value: '753640', url: 'https://store.steampowered.com/app/753640' },
        { source: 'rawg', value: 'outer-wilds', url: 'https://rawg.io/games/outer-wilds' },
      ],
      locks: {},
    },
    priority: 2,
    pin_position: null,
    hidden_from_friends: false,
    protected: null,
    protected_effective: false,
    want_lines: [],
    tags: [],
    custom_fields: {},
    status: 'finished',
    quality: 4,
    enjoyment: 4.5,
    unsplit: false,
    sessions: [makeSession()],
    copies: [],
    hof: { all_time: false, all_time_position: null, period_favourites: [] },
    cover: {
      thumb: '/api/covers/title-tile?title=Outer%20Wilds&kind=thumb',
      tile: '/api/covers/title-tile?title=Outer%20Wilds&kind=tile',
      generated: true,
    },
    covers: [],
    ...overrides,
  };
}

export function hofItem(n: number): HofItemOut {
  return {
    entry_id: `e-top-${String(n)}`,
    session_id: null,
    title: `Top ${String(n)}`,
    position: n,
  };
}

export function makeHof(overrides: Partial<HofOut> = {}): HofOut {
  return {
    medium: 'game',
    all_time: { cap: 10, over_cap: false, items: [] },
    periods: [],
    ...overrides,
  };
}
