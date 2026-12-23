import type { LibraryOut, Medium } from '../../shared/api/client.ts';
import { useIsPhone } from '../../shared/ui/useMediaQuery.ts';
import { defaultColumnIds, type ColumnId } from './columns.ts';
import { CompactList } from './CompactList.tsx';
import { LibraryGrid } from './LibraryGrid.tsx';
import type { RowActions } from './libraryApi.ts';
import { LibraryTable, type RowChecks, type RowSelection } from './LibraryTable.tsx';
import type { Layout } from './layout.ts';
import { useCollapsedGroups } from './useCollapsedGroups.ts';

/**
 * The grouped library: a table (compact rows on the phone) or a grid of tiles.
 * With `actions`, the desktop table edits inline and drags pinned rows; with `checks`, rows
 * get checkboxes for bulk actions.
 */
export function LibraryView({
  library,
  medium,
  layout,
  columns,
  actions,
  selection,
  checks,
  forceOpen,
  moved,
}: {
  library: LibraryOut;
  medium: Medium;
  layout: Layout;
  columns?: readonly ColumnId[] | undefined;
  actions?: RowActions | undefined;
  selection?: RowSelection | undefined;
  checks?: RowChecks | undefined;
  /** Group keys shown open whatever the user's toggles say (while searching). */
  forceOpen?: ReadonlySet<string> | undefined;
  /** Edited rows held out of their sorted place until Re-sort (they get a "moved" marker). */
  moved?: ReadonlyMap<string, string | null> | undefined;
}) {
  const isPhone = useIsPhone();
  const collapse = useCollapsedGroups(medium, forceOpen);
  if (library.groups.length === 0) {
    return <p className="muted">Nothing here yet.</p>;
  }
  if (layout === 'grid') {
    return <LibraryGrid groups={library.groups} collapse={collapse} moved={moved} />;
  }
  if (isPhone) {
    return <CompactList medium={medium} groups={library.groups} collapse={collapse} />;
  }
  return (
    <LibraryTable
      medium={medium}
      columns={columns ?? defaultColumnIds(medium)}
      groups={library.groups}
      collapse={collapse}
      actions={actions}
      selection={selection}
      checks={checks}
      moved={moved}
    />
  );
}
