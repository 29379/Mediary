// Client-side title search in the library (manual testing, stage 11 note): the loaded groups,
// narrowed to the rows whose original or Polish title contains the query.
import type { LibraryOut } from '../../shared/api/client.ts';

/** Lower case without diacritics, so "zolc" finds "Żółć" and "pokemon" finds "Pokémon". */
export function searchKey(text: string): string {
  return text
    .normalize('NFKD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/ł/g, 'l')
    .replace(/Ł/g, 'L')
    .toLowerCase()
    .trim();
}

/** The groups with only the matching rows (counts updated); groups left empty are dropped. */
export function filterGroups(groups: LibraryOut['groups'], query: string): LibraryOut['groups'] {
  const key = searchKey(query);
  if (key === '') {
    return groups;
  }
  return groups
    .map((group) => {
      const items = group.items.filter((item) =>
        [item.title, item.polish_title ?? ''].some((title) => searchKey(title).includes(key)),
      );
      return { ...group, items, count: items.length };
    })
    .filter((group) => group.items.length > 0);
}
