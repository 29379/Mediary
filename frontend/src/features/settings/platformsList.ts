// Pure helpers for the Platforms settings page (stage 31).
import type { PlatformKind, PlatformOut, PlatformPatch } from '../../shared/api/client.ts';

export const KIND_ORDER: readonly PlatformKind[] = [
  'platform',
  'format',
  'store',
  'hardware',
  'any',
];

export const KIND_LABELS: Record<PlatformKind, string> = {
  platform: 'Platform',
  format: 'Format',
  store: 'Store',
  hardware: 'Hardware',
  any: 'Either (want only)',
};

export const KIND_HEADINGS: Record<PlatformKind, string> = {
  platform: 'Platforms',
  format: 'Formats',
  store: 'Stores',
  hardware: 'Hardware',
  any: 'Either (want lines only)',
};

/** Kinds that imply no format: hardware, and "Either" (any platform, any format). */
export function hasFormat(kind: PlatformKind): boolean {
  return kind !== 'hardware' && kind !== 'any';
}

/** The PLATFORMS of each kind, in the server's (name) order; kinds without any are left out. */
export function groupByKind(
  platforms: readonly PlatformOut[],
): readonly { kind: PlatformKind; items: readonly PlatformOut[] }[] {
  return KIND_ORDER.map((kind) => ({
    kind,
    items: platforms.filter((platform) => platform.kind === kind),
  })).filter((group) => group.items.length > 0);
}

export function inUse(platform: PlatformOut): boolean {
  return platform.copies + platform.sessions + platform.want_lines + platform.shopping_items > 0;
}

function plural(count: number, noun: string): string {
  return `${String(count)} ${noun}${count === 1 ? '' : 's'}`;
}

function copies(count: number): string {
  return count === 1 ? '1 copy' : `${String(count)} copies`;
}

/** "2 copies, 1 session" — what uses the PLATFORM; "Unused" when nothing does. */
export function usageText(platform: PlatformOut): string {
  const parts = [
    platform.copies > 0 ? copies(platform.copies) : null,
    platform.sessions > 0 ? plural(platform.sessions, 'session') : null,
    platform.want_lines > 0 ? plural(platform.want_lines, 'want line') : null,
    platform.shopping_items > 0 ? plural(platform.shopping_items, 'shopping item') : null,
  ].filter((part): part is string => part !== null);
  return parts.length === 0 ? 'Unused' : parts.join(', ');
}

/** Why Delete is disabled (the delete rule: a PLATFORM in use is never deleted). */
export function deleteBlockedReason(platform: PlatformOut): string | null {
  return inUse(platform)
    ? `In use (${usageText(platform)}): move those to another platform first.`
    : null;
}

/** The PATCH body for toggling one MEDIUM in a PLATFORM's list (empty = any MEDIUM). */
export function toggleMedium(
  platform: PlatformOut,
  medium: PlatformOut['media'][number],
): PlatformPatch {
  const media = platform.media.includes(medium)
    ? platform.media.filter((m) => m !== medium)
    : [...platform.media, medium];
  return { media };
}
