// Synthetic boss-panel data: three subjects (one rated, one small sample, one empty).
import type {
  SideDataset,
  SideExplorer,
  SideItem,
  SideStats,
  SideSummaryStats,
} from '../../../shared/api/client.ts';

export const DATASET_ID = 'd-1';
export const ALPHA = 's-alpha';
export const BETA = 's-beta';
export const GAMMA = 's-gamma';

export function summary(overrides: Partial<SideSummaryStats> = {}): SideSummaryStats {
  return {
    n: 0,
    mean: null,
    median: null,
    q1: null,
    q3: null,
    sd: null,
    se: null,
    min: null,
    max: null,
    share_top: null,
    share_bottom: null,
    ci_low: null,
    ci_high: null,
    meets_threshold: false,
    small_sample: false,
    near_highest: false,
    near_lowest: false,
    distribution: [0, 0, 0, 0, 0, 0],
    ...overrides,
  };
}

const ALPHA_ALL = summary({
  n: 12,
  mean: 4.25,
  median: 4.5,
  q1: 3.75,
  q3: 5,
  sd: 1.2,
  se: 0.35,
  min: 2,
  max: 6,
  share_top: 0.5,
  share_bottom: 0.08,
  ci_low: 3.55,
  ci_high: 4.95,
  meets_threshold: true,
  near_highest: true,
  distribution: [0, 1, 2, 3, 3, 3],
});
const BETA_ALL = summary({
  n: 4,
  mean: 3,
  median: 3,
  sd: 0.8,
  se: 0.4,
  min: 2,
  max: 4,
  small_sample: true,
  distribution: [0, 1, 2, 1, 0, 0],
});

const perspective = (key: string, group: string | null) => ({ key, group });
const MAIN = perspective('group:Główni', 'Główni');
const OPTIONAL = perspective('group:Opcjonalni', 'Opcjonalni');
const ALL = perspective('all', null);
const POSITIONS = [0, 0.5, 1];

export const STATS: SideStats = {
  rating_values: [1, 2, 3, 4, 5, 6],
  groups: ['Główni', 'Opcjonalni'],
  sources: ['Podstawka', 'DLC'],
  parameters: {
    min_valid_rating: 1,
    small_sample_n: 10,
    window_half_width: 0.15,
    min_items_per_window: 3,
    moving_average_half_window: 2,
  },
  subjects: [
    { id: ALPHA, label: 'Alpha Souls', short_label: 'AS', has_items: true },
    { id: BETA, label: 'Beta Ring', short_label: 'BR', has_items: true },
    { id: GAMMA, label: 'Gamma Borne', short_label: 'GB', has_items: false },
  ],
  perspectives: [MAIN, OPTIONAL, ALL].map((p) => ({
    perspective: p,
    rows: [
      { subject_id: ALPHA, stats: ALPHA_ALL },
      { subject_id: BETA, stats: BETA_ALL },
      { subject_id: GAMMA, stats: summary() },
    ],
    highest: 4.25,
    highest_se: 0.35,
    lowest: 4.25,
    lowest_se: 0.35,
  })),
  group_comparison: [
    {
      subject_id: ALPHA,
      n_first: 6,
      n_second: 6,
      mean_first: 4.8,
      mean_second: 3.7,
      difference: 1.1,
      margin: 0.9,
      clear: true,
      small_sample: false,
    },
    {
      subject_id: BETA,
      n_first: 2,
      n_second: 2,
      mean_first: 3,
      mean_second: 3,
      difference: 0,
      margin: 1.2,
      clear: false,
      small_sample: true,
    },
  ],
  source_comparison: [
    {
      subject_id: ALPHA,
      n_base: 8,
      n_dlc: 4,
      mean_base: 4,
      mean_dlc: 4.75,
      difference: 0.75,
      margin: 1.1,
      clear: false,
      small_sample: false,
    },
  ],
  trends: [
    {
      subject_id: ALPHA,
      all: { n: 12, slope: 1.5, r: 0.6 },
      base: { n: 8, slope: 1.1, r: 0.4 },
      groups: { Główni: { n: 6, slope: 2, r: 0.7 }, Opcjonalni: { n: 6, slope: 0.5, r: 0.2 } },
    },
    {
      subject_id: BETA,
      all: { n: 4, slope: -0.5, r: -0.3 },
      base: { n: 4, slope: -0.5, r: -0.3 },
      groups: {
        Główni: { n: 2, slope: null, r: null },
        Opcjonalni: { n: 2, slope: null, r: null },
      },
    },
  ],
  progression: [MAIN, OPTIONAL, ALL].map((p) => ({
    perspective: p,
    positions: POSITIONS,
    lines: [
      { subject_id: ALPHA, n: 12, enough: true, means: [3.5, 4, 5], counts: [3, 4, 3] },
      { subject_id: BETA, n: 4, enough: false, means: [null, null, null], counts: [0, 0, 0] },
    ],
  })),
  quality: {
    unknown_category_items: 1,
    unknown_categories: ['Secret'],
    unrated_items: 3,
    rated_items: 16,
    empty_subjects: 1,
  },
  questions: {
    perspectives: [MAIN, OPTIONAL, ALL].map((p) => ({
      perspective: p,
      highest_mean: { subject_ids: [ALPHA], value: 4.25, within_margin: [] },
      lowest_mean: { subject_ids: [ALPHA], value: 4.25, within_margin: [] },
      most_consistent: { subject_ids: [ALPHA], value: 1.2, within_margin: [] },
      most_variable: { subject_ids: [ALPHA], value: 1.2, within_margin: [] },
      biggest_increase: { subject_ids: [ALPHA], value: 1.5, within_margin: [BETA] },
      biggest_increase_without_dlc: null,
      excluded: [BETA],
    })),
    first_group_higher: { compared: 2, higher: 1, clearly_higher: 1 },
    dlc_higher: { compared: 1, higher: 1, clearly_higher: 0 },
    rising: { compared: 1, higher: 1, clearly_higher: 0 },
    rising_without_dlc: { compared: 0, higher: 0, clearly_higher: 0 },
  },
};

export function item(id: string, name: string, rating: number, playOrder: number): SideItem {
  return {
    id,
    subject_id: ALPHA,
    name,
    category: 'Main',
    rating,
    play_order: playOrder,
    image_path: null,
    image_url: null,
    note: null,
  };
}

export const ITEMS: SideItem[] = [
  item('i-1', 'Gatekeeper', 3, 0),
  item('i-2', 'Twin Wardens', 6, 1),
  item('i-3', 'Hidden Wyrm', 0, 2),
  item('i-4', 'Final Lord', 2, 3),
];

export function dataset(overrides: Partial<SideDataset> = {}): SideDataset {
  return {
    id: DATASET_ID,
    name: 'FromSoftware bosses',
    rating_min: 1,
    rating_max: 6,
    zero_unrated: true,
    visibility: 'friends',
    parameters: STATS.parameters,
    dictionary: [
      { category: 'Main', group: 'Główni', source: 'Podstawka' },
      { category: 'Optional', group: 'Opcjonalni', source: 'Podstawka' },
    ],
    subjects: [
      { id: ALPHA, label: 'Alpha Souls', short_label: 'AS', position: 0, entry_id: null, items: 4 },
      { id: BETA, label: 'Beta Ring', short_label: 'BR', position: 1, entry_id: null, items: 4 },
      { id: GAMMA, label: 'Gamma Borne', short_label: 'GB', position: 2, entry_id: null, items: 0 },
    ],
    ...overrides,
  };
}

export const EXPLORER: SideExplorer = {
  subject_id: ALPHA,
  perspective: ALL,
  points: [
    {
      item_id: 'i-1',
      name: 'Gatekeeper',
      category: 'Main',
      rating: 3,
      number: 1,
      number_in_subject: 1,
      moving_average: 4.5,
    },
    {
      item_id: 'i-2',
      name: 'Twin Wardens',
      category: 'Main',
      rating: 6,
      number: 2,
      number_in_subject: 2,
      moving_average: 3.67,
    },
    {
      item_id: 'i-4',
      name: 'Final Lord',
      category: 'Main',
      rating: 2,
      number: 3,
      number_in_subject: 4,
      moving_average: 4,
    },
  ],
};
