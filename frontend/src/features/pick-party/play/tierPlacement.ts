// Placing survivors into tiers, as pure functions.

import type { Tier } from './types.ts';

export type Placements = Partial<Record<string, Tier>>;

/** `placements` with `itemId` in `tier` (null takes it out). */
export function place(placements: Placements, itemId: string, tier: Tier | null): Placements {
  const rest = Object.fromEntries(
    Object.entries(placements).filter(([id]) => id !== itemId),
  ) as Placements;
  return tier === null ? rest : { ...rest, [itemId]: tier };
}

/** The survivors not placed yet, in their order. */
export function unplaced(survivors: readonly string[], placements: Placements): string[] {
  return survivors.filter((id) => placements[id] === undefined);
}

/** The survivors in `tier`, in their order. */
export function inTier(survivors: readonly string[], placements: Placements, tier: Tier): string[] {
  return survivors.filter((id) => placements[id] === tier);
}

export function allPlaced(survivors: readonly string[], placements: Placements): boolean {
  return survivors.length > 0 && unplaced(survivors, placements).length === 0;
}

/** Only the placements of current survivors (the server refuses any other). */
export function forSurvivors(survivors: readonly string[], placements: Placements): Placements {
  return Object.fromEntries(
    survivors.flatMap((id) => (placements[id] ? [[id, placements[id]]] : [])),
  ) as Placements;
}
