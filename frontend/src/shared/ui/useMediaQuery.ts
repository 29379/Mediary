import { useCallback, useSyncExternalStore } from 'react';

/** The phone layout's breakpoint (README §11: bottom tabs and compact rows). */
export const PHONE_QUERY = '(max-width: 640px)';

function matches(query: string): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(query).matches;
}

export function useMediaQuery(query: string): boolean {
  const subscribe = useCallback(
    (onChange: () => void) => {
      if (typeof window.matchMedia !== 'function') {
        return () => undefined;
      }
      const list = window.matchMedia(query);
      list.addEventListener('change', onChange);
      return () => {
        list.removeEventListener('change', onChange);
      };
    },
    [query],
  );
  return useSyncExternalStore(subscribe, () => matches(query));
}

export function useIsPhone(): boolean {
  return useMediaQuery(PHONE_QUERY);
}
