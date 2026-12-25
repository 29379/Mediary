// Top per release year (stage 45, ADR-0020): the quality share s of the ranking's blend
// quality × s + enjoyment × (1 − s), set with a slider and remembered per MEDIUM.
import { useCallback, useState } from 'react';

import type { Medium } from '../../shared/api/client.ts';

export const DEFAULT_SHARE = 0.5;
export const SHARE_STEP = 0.1;

export function shareStorageKey(medium: Medium): string {
  return `mediary.dashboards.top-share.${medium}`;
}

/** A share kept on the slider's grid (0, 0.1, … 1); anything else falls back to 0.5. */
export function parseShare(text: string | null): number {
  if (text === null || text.trim() === '') {
    return DEFAULT_SHARE;
  }
  const value = Number(text);
  if (!Number.isFinite(value) || value < 0 || value > 1) {
    return DEFAULT_SHARE;
  }
  return Math.round(value / SHARE_STEP) / 10;
}

export function readShare(medium: Medium): number {
  try {
    return parseShare(window.localStorage.getItem(shareStorageKey(medium)));
  } catch {
    return DEFAULT_SHARE;
  }
}

/** "Quality 70 % · Enjoyment 30 %". */
export function shareLabel(share: number): string {
  const quality = Math.round(share * 100);
  return `Quality ${String(quality)} % · Enjoyment ${String(100 - quality)} %`;
}

/** The share of `medium`, read from localStorage once per MEDIUM and stored on change. */
export function useTopShare(medium: Medium): [number, (share: number) => void] {
  const [shares, setShares] = useState<Partial<Record<Medium, number>>>({});
  const value = shares[medium] ?? readShare(medium);
  const store = useCallback(
    (share: number) => {
      const kept = parseShare(String(share));
      setShares((old) => ({ ...old, [medium]: kept }));
      try {
        window.localStorage.setItem(shareStorageKey(medium), String(kept));
      } catch {
        // Storage unavailable (private mode): keep it for this visit only.
      }
    },
    [medium],
  );
  return [value, store];
}
