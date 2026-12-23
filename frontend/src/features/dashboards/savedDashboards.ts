// Pure logic of the named DASHBOARDS builder (stage 39, README §6): widget lists, the add
// form, copying the preset. Components and hooks stay thin.
import type { Medium, PlatformOut, WidgetConfig, WidgetKind } from '../../shared/api/client.ts';

export type WidgetWidth = WidgetConfig['width'];

export const WIDGET_KINDS: readonly WidgetKind[] = [
  'counts',
  'distributions',
  'scatter',
  'hall-of-fame',
  'top-by-year',
];

export const KIND_LABELS: Record<WidgetKind, string> = {
  counts: 'Counts per period / year',
  distributions: 'Rating distributions',
  scatter: 'Quality vs enjoyment',
  'hall-of-fame': 'Hall of fame',
  'top-by-year': 'Top per release year',
};

/** The preset page's widths: the wide cards there are full here too. */
export const PRESET_WIDTH: Record<WidgetKind, WidgetWidth> = {
  counts: 'full',
  distributions: 'half',
  scatter: 'half',
  'hall-of-fame': 'full',
  'top-by-year': 'full',
};

/** The 5 preset widgets for one MEDIUM, in the preset page's order ("Copy to a new dashboard"). */
export function presetWidgets(medium: Medium): WidgetConfig[] {
  return WIDGET_KINDS.map((kind) => ({
    kind,
    medium,
    platform_id: null,
    title: null,
    width: PRESET_WIDTH[kind],
  }));
}

/** Moves one widget up (-1) or down (+1); out of range leaves the list as it is. */
export function moveWidget<T>(list: readonly T[], index: number, delta: -1 | 1): T[] {
  const target = index + delta;
  if (index < 0 || index >= list.length || target < 0 || target >= list.length) {
    return [...list];
  }
  const next = [...list];
  const [item] = next.splice(index, 1) as [T];
  next.splice(target, 0, item);
  return next;
}

export function removeWidget<T>(list: readonly T[], index: number): T[] {
  return list.filter((_, i) => i !== index);
}

/** The PLATFORMS a widget of this MEDIUM can filter by: platforms, formats and stores of it
 * (never hardware or "Either"), by name. */
export function platformsFor(platforms: readonly PlatformOut[], medium: Medium): PlatformOut[] {
  return platforms
    .filter((p) => p.kind !== 'hardware' && p.kind !== 'any')
    .filter((p) => p.media.length === 0 || p.media.includes(medium))
    .sort((a, b) => a.name.localeCompare(b.name));
}

export interface WidgetDraft {
  readonly kind: WidgetKind;
  readonly medium: Medium;
  readonly platformId: string;
  readonly title: string;
  readonly width: WidgetWidth;
}

export function emptyDraft(medium: Medium): WidgetDraft {
  return { kind: 'counts', medium, platformId: '', title: '', width: 'half' };
}

/** Changing the MEDIUM drops a PLATFORM that doesn't belong to the new one. */
export function withMedium(
  draft: WidgetDraft,
  medium: Medium,
  platforms: readonly PlatformOut[],
): WidgetDraft {
  const keeps = platformsFor(platforms, medium).some((p) => p.id === draft.platformId);
  return { ...draft, medium, platformId: keeps ? draft.platformId : '' };
}

export function draftToConfig(draft: WidgetDraft): WidgetConfig {
  const title = draft.title.trim();
  return {
    kind: draft.kind,
    medium: draft.medium,
    platform_id: draft.platformId || null,
    title: title === '' ? null : title.slice(0, 80),
    width: draft.width,
  };
}

/** A name not yet used by another dashboard: "Games preset", "Games preset 2", … */
export function uniqueName(base: string, taken: readonly string[]): string {
  const used = new Set(taken);
  if (!used.has(base)) {
    return base;
  }
  let n = 2;
  while (used.has(`${base} ${String(n)}`)) {
    n += 1;
  }
  return `${base} ${String(n)}`;
}

/** The distinct MEDIUMS a dashboard's widgets use, in widget order. */
export function dashboardMedia(widgets: readonly WidgetConfig[]): Medium[] {
  return [...new Set(widgets.map((w) => w.medium))];
}

export const PRESET = 'preset';

/** The title a saved widget shows when it has none: the preset title, its MEDIUM and PLATFORM. */
export function widgetHeading(
  config: WidgetConfig,
  mode: 'played' | 'release',
  mediumName: string,
  platformName: string | null,
): string {
  if (config.title) {
    return config.title;
  }
  const base =
    config.kind === 'counts'
      ? mode === 'played'
        ? 'Sessions per period'
        : 'Entries per release year'
      : KIND_LABELS[config.kind];
  return [base, mediumName, platformName].filter(Boolean).join(' · ');
}
