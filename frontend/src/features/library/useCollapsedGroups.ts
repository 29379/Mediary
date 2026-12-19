import { useCallback, useState } from 'react';

import type { Medium } from '../../shared/api/client.ts';

export interface GroupCollapse {
  readonly isCollapsed: (key: string) => boolean;
  readonly toggle: (key: string) => void;
}

/** Group keys that start open; every other group starts collapsed (S9.1). */
export const DEFAULT_OPEN_GROUPS: readonly string[] = ['in_progress'];

/** The user's own open (true) / closed (false) choices, by group key. */
export type GroupOverrides = Readonly<Record<string, boolean>>;

export function groupsStorageKey(medium: Medium): string {
  return `mediary.library.groups.${medium}`;
}

export function isGroupOpen(overrides: GroupOverrides, key: string): boolean {
  return overrides[key] ?? DEFAULT_OPEN_GROUPS.includes(key);
}

export function toggleGroup(overrides: GroupOverrides, key: string): GroupOverrides {
  return { ...overrides, [key]: !isGroupOpen(overrides, key) };
}

function readOverrides(storageKey: string): GroupOverrides {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(storageKey) ?? '{}');
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      return {};
    }
    return Object.fromEntries(
      Object.entries(parsed).filter(
        (pair): pair is [string, boolean] => typeof pair[1] === 'boolean',
      ),
    );
  } catch {
    return {};
  }
}

/**
 * Which group sections are collapsed: all but In progress at first, then as the user left them,
 * remembered per MEDIUM in localStorage. `forceOpen` keys are shown open regardless (search).
 */
export function useCollapsedGroups(medium: Medium, forceOpen?: ReadonlySet<string>): GroupCollapse {
  const storageKey = groupsStorageKey(medium);
  const [state, setState] = useState(() => ({
    storageKey,
    overrides: readOverrides(storageKey),
  }));
  // A different medium: load its own choices.
  const overrides = state.storageKey === storageKey ? state.overrides : readOverrides(storageKey);
  if (state.storageKey !== storageKey) {
    setState({ storageKey, overrides });
  }
  const toggle = useCallback((key: string) => {
    setState((current) => {
      const next = toggleGroup(current.overrides, key);
      try {
        window.localStorage.setItem(current.storageKey, JSON.stringify(next));
      } catch {
        // Storage unavailable (private mode): keep it for this visit only.
      }
      return { ...current, overrides: next };
    });
  }, []);
  const isCollapsed = useCallback(
    (key: string) => !(forceOpen?.has(key) ?? false) && !isGroupOpen(overrides, key),
    [overrides, forceOpen],
  );
  return { isCollapsed, toggle };
}
