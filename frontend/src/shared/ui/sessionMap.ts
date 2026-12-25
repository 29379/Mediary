// A small string → value map in sessionStorage that keeps only the newest entries. History
// entries die with the tab, so per-history-entry state (scroll, the library search) lives here.

/** The stored map, oldest first; anything unreadable counts as empty. */
export function readSessionMap<T>(
  key: string,
  valid: (value: unknown) => value is T,
): Map<string, T> {
  try {
    const parsed: unknown = JSON.parse(window.sessionStorage.getItem(key) ?? '{}');
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
      return new Map();
    }
    return new Map(Object.entries(parsed).filter((pair): pair is [string, T] => valid(pair[1])));
  } catch {
    return new Map();
  }
}

/** `map` with `name` set (moved to the newest place), cut to the newest `limit` entries. */
export function withEntry<T>(map: ReadonlyMap<string, T>, name: string, value: T, limit: number) {
  const next = new Map(map);
  next.delete(name);
  next.set(name, value);
  const extra = next.size - limit;
  [...next.keys()].slice(0, Math.max(0, extra)).forEach((old) => next.delete(old));
  return next;
}

export function writeSessionMap<T>(key: string, map: ReadonlyMap<string, T>): void {
  try {
    window.sessionStorage.setItem(key, JSON.stringify(Object.fromEntries(map)));
  } catch {
    // Storage unavailable (private mode): nothing is remembered.
  }
}
