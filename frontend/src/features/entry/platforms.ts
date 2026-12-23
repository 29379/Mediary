// Which PLATFORMS an entry may pick (round 4, S26 note 4): its MEDIUM's (never hardware, stage
// 31), plus any it already uses, so an older pick still shows.
import type { CopyFormat, EntryOut, Medium, PlatformOut } from '../../shared/api/client.ts';

export function platformFits(platform: PlatformOut, medium: Medium): boolean {
  return platform.media.length === 0 || platform.media.includes(medium);
}

/** The PLATFORMS for the entry's MEDIUM, in the server's order, and the ones it already uses. */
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

/** The format a PLATFORM implies (a Blu-ray is physical), or null when the copy picks one. */
export function impliedFormat(
  platforms: readonly PlatformOut[],
  platformId: string,
): CopyFormat | null {
  return platforms.find((platform) => platform.id === platformId)?.format ?? null;
}
