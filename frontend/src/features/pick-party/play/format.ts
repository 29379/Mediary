// Card text, as pure functions.

import type { PartyCard, PartyProgress } from './types.ts';

/** LENGTH in the MEDIUM's unit ("12 h", "320 pages", "1 h 52 min"). */
export function lengthLabel(card: Pick<PartyCard, 'length' | 'length_unit'>): string | null {
  const { length, length_unit: unit } = card;
  if (length === null || length === undefined || length <= 0) return null;
  if (unit === 'hours') return `${Number(length.toFixed(1))} h`;
  if (unit === 'pages') return `${Math.round(length)} pages`;
  const minutes = Math.round(length);
  const hours = Math.floor(minutes / 60);
  if (hours === 0) return `${minutes} min`;
  return minutes % 60 === 0 ? `${hours} h` : `${hours} h ${minutes % 60} min`;
}

export function swipeProgress(progress: PartyProgress): string {
  return `${progress.swiped} / ${progress.total} swiped`;
}

export function tierProgress(progress: PartyProgress): string {
  if (progress.tiers_done) return 'tiers done';
  return `${progress.tiers_placed} / ${progress.tiers_total} placed`;
}
