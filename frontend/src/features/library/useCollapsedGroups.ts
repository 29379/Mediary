import { useCallback, useState } from 'react';

export interface GroupCollapse {
  readonly isCollapsed: (key: string) => boolean;
  readonly toggle: (key: string) => void;
}

/** Which group sections are collapsed (all open at first). */
export function useCollapsedGroups(): GroupCollapse {
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(() => new Set());
  const toggle = useCallback((key: string) => {
    setCollapsed((current) => {
      const next = new Set(current);
      if (!next.delete(key)) {
        next.add(key);
      }
      return next;
    });
  }, []);
  const isCollapsed = useCallback((key: string) => collapsed.has(key), [collapsed]);
  return { isCollapsed, toggle };
}
