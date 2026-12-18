// Tier editing (pure): drafts, patches, order.
import type { Tier } from './types.ts';

export interface TierDraft {
  readonly label: string;
  readonly colour: string;
}

/** A new tier's starting values; the user renames and recolours it. */
export const NEW_TIER: TierDraft = { label: 'New', colour: '#8a8f98' };

const HEX = /^#[0-9a-f]{6}$/i;

export function isColour(value: string): boolean {
  return HEX.test(value);
}

/** A draft's problem, or null when it can be saved. */
export function draftError(draft: TierDraft): string | null {
  if (draft.label.trim() === '') {
    return 'A tier needs a label.';
  }
  if (!isColour(draft.colour)) {
    return 'The colour must look like #rrggbb.';
  }
  return null;
}

/** Only the changed fields (trimmed label, lower-case colour); null when nothing changed. */
export function tierPatch(
  tier: Tier,
  draft: TierDraft,
): { label?: string; colour?: string } | null {
  const label = draft.label.trim();
  const colour = draft.colour.toLowerCase();
  const patch = {
    ...(label !== tier.label ? { label } : {}),
    ...(colour !== tier.colour.toLowerCase() ? { colour } : {}),
  };
  return Object.keys(patch).length > 0 ? patch : null;
}

/** Tier ids with the tier at `from` moved to `to` (out of range → unchanged). */
export function movedTierIds(tiers: readonly Tier[], from: number, to: number): string[] {
  const ids = [...tiers].sort((a, b) => a.position - b.position).map((tier) => tier.id);
  if (from < 0 || from >= ids.length || to < 0 || to >= ids.length || from === to) {
    return ids;
  }
  const [moved] = ids.splice(from, 1);
  ids.splice(to, 0, moved as string);
  return ids;
}

/** Black or white text, whichever reads better on the tier colour. */
export function labelInk(colour: string): string {
  if (!isColour(colour)) {
    return '#000000';
  }
  const channel = (i: number) => {
    const c = parseInt(colour.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  const luminance = 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
  return luminance > 0.179 ? '#000000' : '#ffffff';
}
