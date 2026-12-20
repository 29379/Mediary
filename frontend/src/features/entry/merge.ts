import type { LibraryItem, LibraryOut } from '../../shared/api/client.ts';
import { filterGroups } from '../library/index.ts';

/** Entries a duplicate can be merged into: title matches, never itself, at most `limit`. */
export function mergeCandidates(
  groups: LibraryOut['groups'],
  query: string,
  selfId: string,
  limit = 8,
): LibraryItem[] {
  if (query.trim() === '') {
    return [];
  }
  return filterGroups(groups, query)
    .flatMap((group) => group.items)
    .filter((item) => item.entry_id !== selfId)
    .slice(0, limit);
}
