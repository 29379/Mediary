import { useEffect } from 'react';

import { readStoredValue, useStoredState } from '../ui/useStoredState.ts';

export type Theme = 'dark' | 'light';

const KEY = 'mediary.theme';
const THEMES: readonly Theme[] = ['dark', 'light'];

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

/** The stored theme (dark by default), for applying before the first render. */
export function storedTheme(): Theme {
  return readStoredValue(KEY, 'dark', THEMES);
}

export function useTheme(): { theme: Theme; toggle: () => void } {
  const [theme, setTheme] = useStoredState<Theme>(KEY, 'dark', THEMES);
  useEffect(() => {
    applyTheme(theme);
  }, [theme]);
  return {
    theme,
    toggle: () => {
      setTheme(theme === 'dark' ? 'light' : 'dark');
    },
  };
}
