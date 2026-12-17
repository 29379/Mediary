// Half-star rating maths (QUALITY / ENJOYMENT: 0.5–5 in half steps, README §5).

export const MAX_STARS = 5;
export const STAR_STEP = 0.5;

export type StarFill = 'full' | 'half' | 'empty';

/** Every value the input offers: 0.5, 1, …, 5. */
export const STAR_VALUES: readonly number[] = Array.from(
  { length: MAX_STARS / STAR_STEP },
  (_, i) => (i + 1) * STAR_STEP,
);

/** How star `index` (0-based) is drawn for `value`. */
export function starFill(value: number | null, index: number): StarFill {
  const filled = (value ?? 0) - index;
  if (filled >= 1) {
    return 'full';
  }
  return filled >= STAR_STEP ? 'half' : 'empty';
}

/** Rounds to the nearest half star within 0.5–5. */
export function clampStars(value: number): number {
  const rounded = Math.round(value / STAR_STEP) * STAR_STEP;
  return Math.min(MAX_STARS, Math.max(STAR_STEP, rounded));
}

/** One keyboard step; from no rating the first step up gives half a star, down stays empty. */
export function stepStars(value: number | null, direction: 1 | -1): number | null {
  if (value === null) {
    return direction === 1 ? STAR_STEP : null;
  }
  if (direction === -1 && value <= STAR_STEP) {
    return null;
  }
  return clampStars(value + direction * STAR_STEP);
}

/** Clicking the value already chosen clears it. */
export function pickStars(current: number | null, picked: number): number | null {
  return current === picked ? null : picked;
}
