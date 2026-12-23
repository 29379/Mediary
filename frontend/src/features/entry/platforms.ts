// Which PLATFORMS an entry may pick (round 4, S26 note 4): its MEDIUM's (never hardware, stage
// 31), plus any it already uses, so an older pick still shows. "Either" (kind any) is offered
// only to want lines (23/12/2026).
import type { EntryOut, Medium, PlatformOut } from '../../shared/api/client.ts';
import { EITHER, FORMAT_LABELS } from '../library/index.ts';

export function platformFits(platform: PlatformOut, medium: Medium): boolean {
  return platform.media.length === 0 || platform.media.includes(medium);
}

/** The PLATFORMS for the entry's MEDIUM, in the server's order, and the ones it already uses.
 * "Either" (kind any) is among them for want lines; copies and sessions use `ownPlatforms`. */
export function platformsForEntry(
  platforms: readonly PlatformOut[],
  entry: EntryOut,
): readonly PlatformOut[] {
  const used = new Set<string>([
    ...entry.copies.map((copy) => copy.platform_id),
    ...entry.want_lines.map((line) => line.platform_id),
    ...entry.sessions.flatMap((session) => (session.platform_id ? [session.platform_id] : [])),
  ]);
  return platforms.filter(
    (platform) =>
      used.has(platform.id) ||
      (platform.kind !== 'hardware' && platformFits(platform, entry.work.medium)),
  );
}

/** The PLATFORMS a COPY or SESSION may use: all but "Either" (unless `keep` already uses it). */
export function ownPlatforms(
  platforms: readonly PlatformOut[],
  keep: readonly string[] = [],
): readonly PlatformOut[] {
  return platforms.filter((platform) => platform.kind !== 'any' || keep.includes(platform.id));
}

/** "3DS (Physical)": a PLATFORM with the format it implies; "Either" for kind any. */
export function platformLabel(platform: PlatformOut): string {
  if (platform.kind === 'any') {
    return platform.name === 'Any platform' ? EITHER : `${EITHER} (${platform.name})`;
  }
  return platform.format ? `${platform.name} (${FORMAT_LABELS[platform.format]})` : platform.name;
}
