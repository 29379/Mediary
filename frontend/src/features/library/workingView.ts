// The table configuration on screen: the selected VIEW plus unsaved changes.
import { useCallback, useState } from 'react';

import type { Medium, ViewIn, ViewOut } from '../../shared/api/client.ts';
import { defaultColumnIds, type ColumnId } from './columns.ts';
import { parseColumns, sameColumns } from './columnState.ts';
import type { Layout } from './layout.ts';

export interface WorkingView {
  readonly layout: Layout;
  readonly columns: readonly ColumnId[];
  /** null = the VIEW's policy, else the medium default. */
  readonly policyId: string | null;
}

/** What a VIEW (or no VIEW: the defaults + the remembered layout) shows. */
export function workingFromView(
  view: ViewOut | null,
  medium: Medium,
  storedLayout: Layout,
): WorkingView {
  if (view === null) {
    return { layout: storedLayout, columns: defaultColumnIds(medium), policyId: null };
  }
  return {
    layout: view.layout,
    columns: parseColumns(view.columns, medium),
    policyId: view.policy_id,
  };
}

export function isWorkingDirty(working: WorkingView, base: WorkingView): boolean {
  return (
    working.layout !== base.layout ||
    working.policyId !== base.policyId ||
    !sameColumns(working.columns, base.columns)
  );
}

/** The request body that saves `working` as a VIEW of `medium`. */
export function viewBody(
  working: WorkingView,
  name: string,
  medium: Medium,
  filters: ViewOut['filters'] = {},
): ViewIn {
  return {
    name,
    medium,
    layout: working.layout,
    columns: [...working.columns],
    filters,
    policy_id: working.policyId,
  };
}

/** The stored VIEW under a new name, without the unsaved changes (PUT replaces the whole VIEW). */
export function renamedViewBody(view: ViewOut, name: string): ViewIn {
  return {
    name,
    medium: view.medium,
    layout: view.layout,
    columns: [...view.columns],
    filters: view.filters,
    policy_id: view.policy_id,
  };
}

/** Unsaved changes on top of the selected VIEW; they reset when another VIEW is picked. */
export function useWorkingView(view: ViewOut | null, medium: Medium, storedLayout: Layout) {
  const key = `${medium}:${view?.id ?? ''}`;
  const [edits, setEdits] = useState<{ key: string; patch: Partial<WorkingView> }>({
    key,
    patch: {},
  });
  const patch = edits.key === key ? edits.patch : {};
  const base = workingFromView(view, medium, storedLayout);
  const working: WorkingView = { ...base, ...patch };

  const change = useCallback(
    (next: Partial<WorkingView>) => {
      setEdits((current) => ({
        key,
        patch: { ...(current.key === key ? current.patch : {}), ...next },
      }));
    },
    [key],
  );
  const discard = useCallback(() => {
    setEdits({ key, patch: {} });
  }, [key]);

  return { working, dirty: isWorkingDirty(working, base), change, discard };
}
