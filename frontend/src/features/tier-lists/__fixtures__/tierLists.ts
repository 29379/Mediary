// Synthetic tier lists shaped by the generated schema types.
import type { Placement, Tier, TierList, TierTile } from '../types.ts';

export const LIST_ID = '11111111-0000-0000-0000-000000000001';
export const TIER_S = 'aaaaaaaa-0000-0000-0000-00000000000s';
export const TIER_A = 'aaaaaaaa-0000-0000-0000-00000000000a';
export const TIER_B = 'aaaaaaaa-0000-0000-0000-00000000000b';

export function tile(entryId: string, title: string, year: number | null = 2020): TierTile {
  return {
    entry_id: entryId,
    title,
    year,
    tile_url: `/api/covers/files/tile/${entryId}.webp`,
    generated: false,
  };
}

export function placed(t: TierTile, tierId: string | null, position: number): Placement {
  return { ...t, tier_id: tierId, position };
}

export const OUTER = tile('e-outer', 'Outer Wilds', 2019);
export const SEKIRO = tile('e-sekiro', 'Sekiro', 2019);
export const NOITA = tile('e-noita', 'Noita', 2020);
export const HADES = tile('e-hades', 'Hades', 2020);
export const CELESTE = tile('e-celeste', 'Celeste', 2018);

export const TIERS: Tier[] = [
  { id: TIER_S, label: 'S', colour: '#ff7f7f', position: 0 },
  { id: TIER_A, label: 'A', colour: '#ffbf7f', position: 1 },
  { id: TIER_B, label: 'B', colour: '#ffdf7f', position: 2 },
];

/** S: Outer Wilds, Sekiro · A: Noita · B: empty; tray: Hades, Celeste. */
export function tierList(overrides: Partial<TierList> = {}): TierList {
  return {
    id: LIST_ID,
    name: 'Best of 2019',
    medium: 'game',
    kind: 'tier_list',
    scope: {
      statuses: ['finished'],
      period_id: null,
      release_year_from: 2015,
      release_year_to: null,
    },
    tiers: TIERS,
    placements: [placed(OUTER, TIER_S, 0), placed(SEKIRO, TIER_S, 1), placed(NOITA, TIER_A, 0)],
    ...overrides,
  };
}

export function ranking(): TierList {
  return tierList({
    name: 'Top games',
    kind: 'ranking',
    tiers: [],
    placements: [placed(SEKIRO, null, 0), placed(OUTER, null, 1)],
  });
}

export const TRAY_TILES: TierTile[] = [CELESTE, HADES];
