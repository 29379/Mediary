// Pure PIN helpers: pinned rows lead their group, in the order they were dragged.
import type { LibraryGroup, LibraryOut } from '../../shared/api/client.ts';

/** The entry ids of a group's pinned rows, in their shown order. */
export function pinnedIds(group: LibraryGroup): readonly string[] {
  return group.items.filter((item) => item.pin_position !== null).map((item) => item.entry_id);
}

/**
 * The pinned order after dragging `activeId` onto `overId`; null when nothing moves
 * (same place, or either id is not pinned in this list).
 */
export function reorderPins(
  ids: readonly string[],
  activeId: string,
  overId: string,
): readonly string[] | null {
  const from = ids.indexOf(activeId);
  const to = ids.indexOf(overId);
  if (from === -1 || to === -1 || from === to) {
    return null;
  }
  const next = [...ids];
  next.splice(from, 1);
  next.splice(to, 0, activeId);
  return next;
}

/** The library with one group's pinned rows put in `ids` order (an optimistic update). */
export function applyPinOrder(
  library: LibraryOut,
  groupKey: string,
  ids: readonly string[],
): LibraryOut {
  return {
    ...library,
    groups: library.groups.map((group) => {
      if (group.key !== groupKey) {
        return group;
      }
      const pinned = ids.flatMap((id, position) => {
        const item = group.items.find((candidate) => candidate.entry_id === id);
        return item ? [{ ...item, pin_position: position }] : [];
      });
      const rest = group.items.filter((item) => !ids.includes(item.entry_id));
      return { ...group, items: [...pinned, ...rest] };
    }),
  };
}
