// The swipe gesture as pure functions (no gesture library): a drag far or fast enough decides.

import type { Vote } from './types.ts';

/** A drag past this share of the card's width decides, … */
export const DISTANCE_SHARE = 0.3;
/** … or one at least this fast (px / ms) and this far (px). */
export const FLICK_SPEED = 0.6;
export const FLICK_DISTANCE = 40;

export interface DragSample {
  readonly dx: number; // px, right positive
  readonly dy: number;
  readonly ms: number; // since the pointer went down
}

/** "yes" for a decided drag to the right, "no" to the left, null to snap back. A mostly
 * vertical drag (scrolling) never decides. */
export function swipeDecision(sample: DragSample, cardWidth: number): Vote | null {
  const { dx, dy, ms } = sample;
  if (Math.abs(dy) > Math.abs(dx)) {
    return null;
  }
  const far = Math.abs(dx) >= cardWidth * DISTANCE_SHARE;
  const flick = Math.abs(dx) >= FLICK_DISTANCE && Math.abs(dx) / Math.max(ms, 1) >= FLICK_SPEED;
  if (!far && !flick) {
    return null;
  }
  return dx > 0 ? 'yes' : 'no';
}

/** The card's transform while dragged: follows the pointer, tilting up to 12°. */
export function dragTransform(dx: number, cardWidth: number): string {
  const tilt = Math.max(-12, Math.min(12, (dx / Math.max(cardWidth, 1)) * 20));
  return `translateX(${dx}px) rotate(${tilt.toFixed(1)}deg)`;
}

/** The next card this side hasn't voted on, in card order (null = all voted). */
export function nextCard<T extends { id: string }>(
  cards: readonly T[],
  votes: Readonly<Record<string, unknown>>,
): T | null {
  return cards.find((card) => !(card.id in votes)) ?? null;
}

/** The arrow keys as votes (desktop). */
export function keyVote(key: string): Vote | null {
  if (key === 'ArrowRight') return 'yes';
  if (key === 'ArrowLeft') return 'no';
  return null;
}
