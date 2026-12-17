// Synthetic library data shaped by the generated schema types.
import type { LibraryItem, LibraryOut } from '../../../shared/api/client.ts';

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
    owned: false,
    want: 'no',
    tags: [],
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
