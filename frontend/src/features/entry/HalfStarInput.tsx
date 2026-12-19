import type { KeyboardEvent } from 'react';

import { MAX_STARS, STAR_STEP, pickStars, starFill, stepStars } from './stars.ts';
import './stars.css';

function starsText(value: number | null): string {
  return value === null ? 'Not rated' : `${String(value)} of ${String(MAX_STARS)} stars`;
}

const STEP_KEYS: Record<string, 1 | -1> = {
  ArrowRight: 1,
  ArrowUp: 1,
  ArrowLeft: -1,
  ArrowDown: -1,
};

/**
 * A 0.5–5 rating in half steps. Click the left or right half of a star; clicking the chosen
 * value again clears it. Keyboard: arrows step by half a star, Delete / Backspace clears.
 */
export function HalfStarInput({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
}) {
  const onKeyDown = (event: KeyboardEvent) => {
    const direction = STEP_KEYS[event.key];
    if (direction !== undefined) {
      event.preventDefault();
      onChange(stepStars(value, direction));
    } else if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      onChange(null);
    }
  };
  return (
    <div className="half-stars">
      <div
        className="stars"
        role="slider"
        tabIndex={0}
        aria-label={label}
        aria-valuemin={STAR_STEP}
        aria-valuemax={MAX_STARS}
        aria-valuenow={value ?? undefined}
        aria-valuetext={starsText(value)}
        onKeyDown={onKeyDown}
      >
        {Array.from({ length: MAX_STARS }, (_, index) => (
          <span key={index} className={`star star-${starFill(value, index)}`}>
            {[index + STAR_STEP, index + 1].map((half) => (
              <button
                key={half}
                type="button"
                tabIndex={-1}
                className="star-hit"
                aria-label={`${label} ${String(half)}`}
                aria-pressed={value === half}
                onClick={() => {
                  onChange(pickStars(value, half));
                }}
              />
            ))}
          </span>
        ))}
      </div>
      <span className="stars-value muted">{value === null ? '–' : `${String(value)}★`}</span>
    </div>
  );
}

/** A read-only star row for summaries. */
export function StarsDisplay({ value, label }: { value: number | null; label: string }) {
  return (
    <span className="stars stars-readonly" role="img" aria-label={`${label}: ${starsText(value)}`}>
      {Array.from({ length: MAX_STARS }, (_, index) => (
        <span key={index} className={`star star-${starFill(value, index)}`} />
      ))}
    </span>
  );
}
