// Deferred re-sorting (README §5, stage 30): a row edited in the table keeps its place until
// "Re-sort (n)" or a reload, while its cells, the group counts and its score breakdown follow
// the server at once. Pure: the hook in useDeferredOrder.ts keeps the state.
import type { LibraryGroup, LibraryItem, LibraryOut } from '../../shared/api/client.ts';

/** The tooltip of a held row that is out of its sorted place. */
export const MOVED_HINT = 'Edited: stays here until Re-sort';

export interface DeferredLibrary {
  /** What the table shows: the server's library with the held rows where they were. */
  readonly library: LibraryOut;
  /** Held rows shown somewhere else than the server would put them (the "moved" marker). */
  readonly moved: ReadonlySet<string>;
}

interface Place {
  readonly group: string;
  readonly index: number;
}

function places(library: LibraryOut): Map<string, Place> {
  const found = new Map<string, Place>();
  for (const group of library.groups) {
    group.items.forEach((item, index) => {
      found.set(item.entry_id, { group: group.key, index });
    });
  }
  return found;
}

/** Group keys in the server's order, with the anchor's groups that only held rows still
 * need put back after the group they followed (or first). */
function groupOrder(anchor: LibraryOut, next: LibraryOut, needed: ReadonlySet<string>): string[] {
  const order = next.groups.map((group) => group.key);
  let previous: string | null = null;
  for (const group of anchor.groups) {
    if (!order.includes(group.key) && needed.has(group.key)) {
      const at = previous === null ? 0 : order.indexOf(previous) + 1;
      order.splice(at, 0, group.key);
    }
    if (order.includes(group.key)) {
      previous = group.key;
    }
  }
  return order;
}

/**
 * The library to show. `anchor` is what was on screen when a row was held; every held row
 * still in `next` stays in its anchor group, right after the row it followed there. Other
 * rows, every cell value and every group count come from `next`.
 */
export function deferOrder(
  anchor: LibraryOut | null,
  next: LibraryOut,
  held: ReadonlySet<string>,
): DeferredLibrary {
  if (anchor === null || held.size === 0) {
    return { library: next, moved: new Set() };
  }
  const fresh = new Map<string, LibraryItem>();
  for (const group of next.groups) {
    for (const item of group.items) {
      fresh.set(item.entry_id, item);
    }
  }
  const kept = new Set([...held].filter((id) => fresh.has(id)));
  const anchorGroups = new Map(anchor.groups.map((group) => [group.key, group]));
  const keptGroups = new Set(
    anchor.groups
      .filter((group) => group.items.some((item) => kept.has(item.entry_id)))
      .map((group) => group.key),
  );
  const nextGroups = new Map(next.groups.map((group) => [group.key, group]));

  const groups: LibraryGroup[] = groupOrder(anchor, next, keptGroups).map((key) => {
    const server = nextGroups.get(key);
    const items = (server?.items ?? []).filter((item) => !kept.has(item.entry_id));
    const before = anchorGroups.get(key)?.items ?? [];
    before.forEach((old, index) => {
      if (!kept.has(old.entry_id)) {
        return;
      }
      // After the nearest earlier anchor row that is still in this group.
      const shown = new Set(items.map((item) => item.entry_id));
      let at = 0;
      for (let back = index - 1; back >= 0; back -= 1) {
        const neighbour = before[back];
        if (neighbour !== undefined && shown.has(neighbour.entry_id)) {
          at = items.findIndex((item) => item.entry_id === neighbour.entry_id) + 1;
          break;
        }
      }
      const item = fresh.get(old.entry_id);
      if (item !== undefined) {
        items.splice(at, 0, item);
      }
    });
    const label = server?.label ?? anchorGroups.get(key)?.label ?? key;
    return { key, label, count: server?.count ?? 0, items };
  });

  const result: LibraryOut = { ...next, groups };
  const want = places(next);
  const have = places(result);
  const moved = new Set(
    [...kept].filter((id) => {
      const a = want.get(id);
      const b = have.get(id);
      return a === undefined || b === undefined || a.group !== b.group || a.index !== b.index;
    }),
  );
  return { library: result, moved };
}
