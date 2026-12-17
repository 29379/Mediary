import { useCallback, useState } from 'react';

function read<T extends string>(key: string, fallback: T, allowed: readonly T[]): T {
  try {
    const stored = window.localStorage.getItem(key);
    return allowed.find((value) => value === stored) ?? fallback;
  } catch {
    return fallback;
  }
}

/** A string state remembered in localStorage; unknown stored values fall back. */
export function useStoredState<T extends string>(
  key: string,
  fallback: T,
  allowed: readonly T[],
): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => read(key, fallback, allowed));
  const store = useCallback(
    (next: T) => {
      setValue(next);
      try {
        window.localStorage.setItem(key, next);
      } catch {
        // Storage unavailable (private mode): keep it for this visit only.
      }
    },
    [key],
  );
  return [value, store];
}

export const readStoredValue = read;
