// The Wanted page's filters (stage 31): pure, so the query parameters are testable.
import type { CopyFormat, Medium, PlatformOut, WantedSort } from '../../shared/api/client.ts';

export type DrmChoice = 'any' | 'drm_free' | 'drm';

export interface WantedFilters {
  readonly medium: Medium | null;
  readonly platformId: string | null;
  readonly format: CopyFormat | null;
  readonly drm: DrmChoice;
  readonly sort: WantedSort;
}

export const NO_FILTERS: WantedFilters = {
  medium: null,
  platformId: null,
  format: null,
  drm: 'any',
  sort: 'priority',
};

export const DRM_LABELS: Record<DrmChoice, string> = {
  any: 'Any',
  drm_free: 'DRM-free only',
  drm: 'With DRM only',
};

export const SORT_LABELS: Record<WantedSort, string> = {
  priority: 'Priority',
  title: 'Title',
};

/** The `GET /api/wanted` query for the filters (unset ones are left out). */
export function wantedQuery(filters: WantedFilters) {
  return {
    medium: filters.medium,
    platform_id: filters.platformId,
    format: filters.format,
    drm_free: filters.drm === 'any' ? null : filters.drm === 'drm_free',
    sort: filters.sort,
  };
}

/** PLATFORMS a want line can be on (never hardware), for the platform filter. */
export function filterPlatforms(platforms: readonly PlatformOut[]): readonly PlatformOut[] {
  return platforms.filter((platform) => platform.kind !== 'hardware');
}

/** Hardware the user wants (kind hardware, state wanted), listed apart on the page. */
export function wantedHardware(platforms: readonly PlatformOut[]): readonly PlatformOut[] {
  return platforms.filter(
    (platform) => platform.kind === 'hardware' && platform.hardware_state === 'wanted',
  );
}
