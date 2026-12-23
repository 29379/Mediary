import type { StoredFile } from '../../shared/api/client.ts';

/** `1 536` → `1.5 kB`; decimal units, like the Windows Explorer column. */
export function formatSize(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  const units = ['kB', 'MB', 'GB'];
  let value = bytes / 1000;
  let unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit += 1;
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}

/** The server sends naive UTC times; show them in local time. */
export function formatTime(createdAt: string): string {
  return new Date(`${createdAt}Z`).toLocaleString();
}

export function describeFile(file: StoredFile): string {
  return `${formatTime(file.created_at)} · ${formatSize(file.size)}`;
}

export function exportUrl(name: string): string {
  return `/api/exports/${encodeURIComponent(name)}`;
}

/** A FRIENDS FILE (stage 40) download link. */
export function friendsExportUrl(name: string): string {
  return `/api/friends/exports/${encodeURIComponent(name)}`;
}

/** "242 entries · 260 sessions · 3 tombstones": what went into a FRIENDS FILE. */
export function friendsCounts(counts: Record<string, number>): string {
  const label = (key: string) => key.replace('_', ' ');
  return [
    'entries',
    'sessions',
    'copies',
    'want_lines',
    'all_time',
    'period_favourites',
    'tombstones',
  ]
    .filter((key) => key in counts)
    .map((key) => `${String(counts[key])} ${label(key)}`)
    .join(' · ');
}
