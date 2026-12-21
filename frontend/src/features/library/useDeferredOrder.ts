// Holds edited rows in place until "Re-sort (n)" (README §5, stage 30). The merge is pure in
// deferredOrder.ts; this keeps the held rows and the anchor (what was on screen at the edit).
import { useCallback, useMemo, useState } from 'react';

import type { LibraryItem, LibraryOut } from '../../shared/api/client.ts';
import { deferOrder, type DeferredLibrary } from './deferredOrder.ts';
import type { RowActions } from './libraryApi.ts';

interface Held {
  /** The scope (view + policy) the rows were held in; another scope shows the server order. */
  readonly scope: string;
  readonly anchor: LibraryOut | null;
  readonly ids: ReadonlySet<string>;
}

const NOTHING: ReadonlySet<string> = new Set();

export interface DeferredOrder {
  /** What to show; undefined while the library loads. */
  readonly shown: DeferredLibrary | undefined;
  /** Rows out of place (the n of "Re-sort (n)"). */
  readonly outOfPlace: number;
  /** Keep this row where it is now, whatever the next server order says. */
  readonly hold: (entryId: string) => void;
  /** Show the server's order again. */
  readonly resort: () => void;
}

/** `scope` changes (another VIEW or SORT POLICY) drop every held row: that re-sorts. A reload
 * or another MEDIUM starts with fresh state anyway. */
export function useDeferredOrder(server: LibraryOut | undefined, scope: string): DeferredOrder {
  const [held, setHeld] = useState<Held>({ scope, anchor: null, ids: NOTHING });
  const current = held.scope === scope ? held : { scope, anchor: null, ids: NOTHING };
  const shown = useMemo(
    () => (server === undefined ? undefined : deferOrder(current.anchor, server, current.ids)),
    [server, current.anchor, current.ids],
  );
  const onScreen = shown?.library ?? null;

  const hold = useCallback(
    (entryId: string) => {
      setHeld((before) => {
        const ids = before.scope === scope ? before.ids : NOTHING;
        return { scope, anchor: onScreen, ids: new Set([...ids, entryId]) };
      });
    },
    [scope, onScreen],
  );
  const resort = useCallback(() => {
    setHeld({ scope, anchor: null, ids: NOTHING });
  }, [scope]);
  return { shown, outOfPlace: shown?.moved.size ?? 0, hold, resort };
}

/** The row actions whose edits hold the row in place (not the pin drag: it sets the order). */
export function holdingActions(actions: RowActions, hold: (entryId: string) => void): RowActions {
  const held =
    <A extends unknown[]>(edit: (item: LibraryItem, ...args: A) => void) =>
    (item: LibraryItem, ...args: A) => {
      hold(item.entry_id);
      edit(item, ...args);
    };
  return {
    ...actions,
    setPriority: held(actions.setPriority),
    setStatus: held(actions.setStatus),
    setRating: held(actions.setRating),
    togglePin: held(actions.togglePin),
  };
}
