import type { LibraryOut, Medium } from '../../shared/api/client.ts';
import { useIsPhone } from '../../shared/ui/useMediaQuery.ts';
import { CompactList } from './CompactList.tsx';
import { LibraryGrid } from './LibraryGrid.tsx';
import { LibraryTable } from './LibraryTable.tsx';
import type { Layout } from './layout.ts';
import { useCollapsedGroups } from './useCollapsedGroups.ts';

/** The grouped library: a table (compact rows on the phone) or a grid of tiles. */
export function LibraryView({
  library,
  medium,
  layout,
}: {
  library: LibraryOut;
  medium: Medium;
  layout: Layout;
}) {
  const isPhone = useIsPhone();
  const collapse = useCollapsedGroups();
  if (library.groups.length === 0) {
    return <p className="muted">Nothing here yet.</p>;
  }
  if (layout === 'grid') {
    return <LibraryGrid groups={library.groups} collapse={collapse} />;
  }
  if (isPhone) {
    return <CompactList groups={library.groups} collapse={collapse} />;
  }
  return <LibraryTable medium={medium} groups={library.groups} collapse={collapse} />;
}
