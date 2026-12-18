// TIER LIST API types (generated schema aliases) and kind labels.
import type { Schemas } from '../../shared/api/client.ts';

export type TierList = Schemas['TierListOut'];
export type TierListSummary = Schemas['TierListSummaryOut'];
export type TierListKind = Schemas['TierListKind'];
export type Tier = Schemas['TierOut'];
export type TierTile = Schemas['TierTileOut'];
export type Placement = Schemas['PlacementOut'];
export type TierScope = Schemas['TierScope'];

export const KIND_LABELS: Record<TierListKind, string> = {
  tier_list: 'Tier list',
  ranking: 'Ranking',
};
