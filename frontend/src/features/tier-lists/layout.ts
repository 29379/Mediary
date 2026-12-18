// Tile moves in the editor (pure). A layout maps a container (the tray, a tier, or a RANKING's
// single row) to its ENTRY ids in order; it mirrors the backend's `tierlists/placement.py`.
import type { TierList, TierTile } from './types.ts';

export const TRAY = 'tray';
export const RANKING_ROW = 'ranking';

/** The tray, a tier id, or the RANKING row. */
export type ContainerKey = string;
export type Layout = Readonly<Record<ContainerKey, readonly string[]>>;

/** Where a tile goes: the container and its index there once the tile has left its old place. */
export interface Drop {
  readonly entryId: string;
  readonly target: ContainerKey;
  readonly index: number;
}

/** dnd-kit droppable id of a container (tile ids are ENTRY ids, so these are prefixed). */
export function containerDropId(key: ContainerKey): string {
  return `container:${key}`;
}

function containerFromDropId(id: string): ContainerKey | null {
  return id.startsWith('container:') ? id.slice('container:'.length) : null;
}

/** The containers a list shows, top to bottom (the tray last). */
export function containerKeys(list: TierList): ContainerKey[] {
  const rows = list.kind === 'ranking' ? [RANKING_ROW] : sortedTiers(list).map((tier) => tier.id);
  return [...rows, TRAY];
}

export function sortedTiers(list: TierList): TierList['tiers'] {
  return [...list.tiers].sort((a, b) => a.position - b.position);
}

/** The tier id the API expects for a container (null = the RANKING row). */
export function tierIdOf(key: ContainerKey): string | null {
  return key === RANKING_ROW ? null : key;
}

/** The list's placements plus the tray, by container, in order. */
export function layoutOf(list: TierList, tray: readonly TierTile[]): Layout {
  const layout: Record<ContainerKey, string[]> = {};
  for (const key of containerKeys(list)) {
    layout[key] = [];
  }
  const placements = [...list.placements].sort((a, b) => a.position - b.position);
  for (const placement of placements) {
    const key = placement.tier_id ?? RANKING_ROW;
    layout[key]?.push(placement.entry_id);
  }
  const placed = new Set(list.placements.map((p) => p.entry_id));
  layout[TRAY] = tray.map((tile) => tile.entry_id).filter((id) => !placed.has(id));
  return layout;
}

export function containerOf(layout: Layout, entryId: string): ContainerKey | null {
  return Object.keys(layout).find((key) => layout[key]?.includes(entryId)) ?? null;
}

/**
 * The move a drop means: over a container → its end; over a tile → that tile's index (before it
 * when coming from elsewhere, its place when moving within the container). Null = no change.
 */
export function dropMove(layout: Layout, activeId: string, overId: string | null): Drop | null {
  if (overId === null) {
    return null;
  }
  const from = containerOf(layout, activeId);
  const overContainer = containerFromDropId(overId);
  const target = overContainer ?? containerOf(layout, overId);
  if (from === null || target === null || !(target in layout)) {
    return null;
  }
  const others = (layout[target] ?? []).filter((id) => id !== activeId);
  const index = overContainer !== null ? others.length : (layout[target] ?? []).indexOf(overId);
  if (target === from && (layout[from] ?? []).indexOf(activeId) === index) {
    return null;
  }
  if (target === TRAY && from === TRAY) {
    return null; // the tray has no order of its own (it is sorted by title)
  }
  return { entryId: activeId, target, index: Math.max(0, Math.min(index, others.length)) };
}

/** `drop` applied to a layout: the tile leaves its container and is inserted at the index. */
export function moveTile(layout: Layout, drop: Drop): Layout {
  const result: Record<ContainerKey, string[]> = {};
  for (const [key, ids] of Object.entries(layout)) {
    result[key] = ids.filter((id) => id !== drop.entryId);
  }
  const ids = result[drop.target] ?? [];
  ids.splice(Math.max(0, Math.min(drop.index, ids.length)), 0, drop.entryId);
  result[drop.target] = ids;
  return result;
}

/**
 * The list as it looks after `drop` (for showing a move before the server answers). Tiles come
 * from the list or the tray; a drop on the tray takes the tile off the list.
 */
export function applyDrop(list: TierList, tray: readonly TierTile[], drop: Drop): TierList {
  const layout = moveTile(layoutOf(list, tray), drop);
  const tiles = new Map<string, TierTile>();
  for (const tile of [...tray, ...list.placements]) {
    tiles.set(tile.entry_id, tile);
  }
  const placements = containerKeys(list)
    .filter((key) => key !== TRAY)
    .flatMap((key) =>
      (layout[key] ?? []).flatMap((entryId, position) => {
        const tile = tiles.get(entryId);
        return tile
          ? [
              {
                entry_id: tile.entry_id,
                title: tile.title,
                year: tile.year,
                tile_url: tile.tile_url,
                generated: tile.generated,
                tier_id: tierIdOf(key),
                position,
              },
            ]
          : [];
      }),
    );
  return { ...list, placements };
}
