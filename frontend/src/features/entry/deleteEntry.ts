// What deleting an ENTRY takes with it, listed in the confirmation dialog.
import type { EntryOut } from '../../shared/api/client.ts';

function plural(count: number, one: string, many: string): string {
  return `${String(count)} ${count === 1 ? one : many}`;
}

/** The parts of `entry` that go with it (README §5: the WORK, its SESSIONS, COPIES, COVERS, HoF). */
export function deleteConsequences(entry: EntryOut): string[] {
  const notes = entry.sessions.filter((session) => session.note).length;
  const parts = [
    plural(entry.sessions.length, 'session', 'sessions') +
      (notes > 0 ? ` (${plural(notes, 'thoughts note', 'thoughts notes')})` : ''),
  ];
  if (entry.copies.length > 0) {
    parts.push(plural(entry.copies.length, 'copy', 'copies'));
  }
  if (entry.covers.length > 0) {
    parts.push(plural(entry.covers.length, 'cover', 'covers'));
  }
  if (entry.hof.all_time) {
    parts.push('its place on the 🏆 all-time list');
  }
  if (entry.hof.period_favourites.length > 0) {
    parts.push(
      `its ❤️ favourite places (${entry.hof.period_favourites.map((f) => f.period_name).join(', ')})`,
    );
  }
  parts.push('its places in tier lists and rankings');
  return parts;
}
