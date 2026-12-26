// Synthetic library data shaped by the generated schema types.
import type { LibraryItem, LibraryOut, PolicyOut, ViewOut } from '../../../shared/api/client.ts';
import { groupsStorageKey } from '../useCollapsedGroups.ts';

let counter = 0;

export function makeItem(overrides: Partial<LibraryItem> = {}): LibraryItem {
  counter += 1;
  const id = `00000000-0000-4000-8000-${String(counter).padStart(12, '0')}`;
  const title = overrides.title ?? `Game ${String(counter)}`;
  return {
    entry_id: id,
    work_id: id,
    medium: 'game',
    title,
    original_title: title,
    polish_title: null,
    release_date: '2019-05-28',
    release_precision: 'day',
    release_year: 2019,
    unreleased: false,
    length: 10,
    priority: 3,
    pin_position: null,
    hidden_from_friends: false,
    owned: false,
    want_lines: [],
    tags: [],
    creators: [],
    parts: null,
    sections: null,
    session_id: `s-${id}`,
    rated_session_id: `s-${id}`,
    progress: null,
    status: 'backlog',
    quality: null,
    enjoyment: null,
    unsplit: false,
    finish_date: null,
    platform: 'PC',
    all_time: false,
    period_favourite: false,
    note_excerpt: null,
    cover: {
      thumb: `/api/covers/title-tile?title=${encodeURIComponent(title)}&kind=thumb`,
      tile: `/api/covers/title-tile?title=${encodeURIComponent(title)}&kind=tile`,
      generated: true,
    },
    breakdown: {
      est_hours: 10,
      length_estimated: false,
      priority: 3,
      priority_estimated: false,
      owned: false,
      length_term: 0.5,
      priority_term: 4.5,
      owned_term: 0,
      total: 5,
    },
    ...overrides,
  };
}

export const LIBRARY: LibraryOut = {
  medium: 'game',
  policy_id: null,
  policy_name: 'Spreadsheet order',
  total: 4,
  groups: [
    {
      key: 'all_time',
      label: '🏆 All-time',
      count: 1,
      items: [
        makeItem({
          title: 'Outer Wilds',
          status: 'finished',
          quality: 5,
          enjoyment: 4.5,
          all_time: true,
          note_excerpt: 'The best ending.',
        }),
      ],
    },
    {
      key: 'backlog',
      label: 'Backlog',
      count: 2,
      items: [
        makeItem({ title: 'Silent Hill', polish_title: 'Cicha Góra', length: 8, priority: 1 }),
        makeItem({
          title: 'Mystery Game',
          length: null,
          priority: null,
          breakdown: {
            est_hours: 12,
            length_estimated: true,
            priority: 10,
            priority_estimated: true,
            owned: false,
            length_term: 0.6,
            priority_term: 15,
            owned_term: 0,
            total: 15.6,
          },
        }),
      ],
    },
    {
      key: 'unreleased',
      label: 'Unreleased',
      count: 1,
      items: [makeItem({ title: 'Future Game', unreleased: true, release_year: null })],
    },
  ],
};

export const POLICY: PolicyOut = {
  id: 'p-sheet',
  name: 'Spreadsheet order',
  default_for: ['all', 'game'],
  config: {
    groups: [
      {
        key: 'all_time',
        label: '🏆 All-time',
        hof_tier: 'all_time',
        status: null,
        unreleased: null,
        pinned: null,
      },
      {
        key: 'backlog',
        label: 'Backlog',
        hof_tier: null,
        status: ['backlog'],
        unreleased: false,
        pinned: null,
      },
      {
        key: 'unreleased',
        label: 'Unreleased',
        hof_tier: null,
        status: ['backlog'],
        unreleased: true,
        pinned: null,
      },
    ],
    sort: [{ key: 'score', descending: false }],
    weights: { length: 0.05, priority: 1.5, owned: 0 },
    quality_share: 0.5,
  },
};

export const OTHER_POLICY: PolicyOut = {
  ...POLICY,
  id: 'p-short',
  name: 'Shortest first',
  default_for: [],
  config: { ...POLICY.config, weights: { length: 1, priority: 0, owned: 0 } },
};

export const VIEW: ViewOut = {
  id: 'v-short',
  name: 'Short games',
  medium: 'game',
  layout: 'table',
  columns: ['title', 'score'],
  filters: {},
  policy_id: 'p-short',
};

/** The fixture item with this title (throws when missing). */
export function libraryItem(title: string): LibraryItem {
  const item = LIBRARY.groups.flatMap((group) => group.items).find((i) => i.title === title);
  if (!item) {
    throw new Error(`No fixture item ${title}`);
  }
  return item;
}

/** Groups start collapsed except In progress (S9.1); tests that read rows open them first. */
export function openAllGroups(library: LibraryOut = LIBRARY): void {
  const open = Object.fromEntries(library.groups.map((group) => [group.key, true]));
  window.localStorage.setItem(groupsStorageKey(library.medium ?? 'game'), JSON.stringify(open));
}
