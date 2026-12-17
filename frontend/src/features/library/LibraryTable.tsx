import type { LibraryGroup, Medium } from '../../shared/api/client.ts';
import { Cover } from './cells.tsx';
import { ColumnCell } from './ColumnCell.tsx';
import { columnsFor } from './columns.ts';
import { GroupHeader } from './GroupHeader.tsx';
import type { GroupCollapse } from './useCollapsedGroups.ts';

export function LibraryTable({
  medium,
  groups,
  collapse,
}: {
  medium: Medium;
  groups: readonly LibraryGroup[];
  collapse: GroupCollapse;
}) {
  const columns = columnsFor(medium);
  return (
    <table className="library-table">
      <thead>
        <tr>
          <th scope="col" className="col-cover">
            <span className="visually-hidden">Cover</span>
          </th>
          {columns.map((column) => (
            <th key={column.id} scope="col" className={column.numeric ? 'numeric' : undefined}>
              {column.label}
            </th>
          ))}
        </tr>
      </thead>
      {groups.map((group) => {
        const collapsed = collapse.isCollapsed(group.key);
        return (
          <tbody key={group.key} className="group">
            <tr className="group-row">
              <th scope="rowgroup" colSpan={columns.length + 1}>
                <GroupHeader
                  label={group.label}
                  count={group.count}
                  collapsed={collapsed}
                  onToggle={() => {
                    collapse.toggle(group.key);
                  }}
                />
              </th>
            </tr>
            {!collapsed &&
              group.items.map((item) => (
                <tr key={item.entry_id} className="item-row">
                  <td className="col-cover">
                    <Cover item={item} kind="thumb" />
                  </td>
                  {columns.map((column) => (
                    <td
                      key={column.id}
                      className={`col-${column.id}${column.numeric ? ' numeric' : ''}`}
                    >
                      <ColumnCell id={column.id} item={item} />
                    </td>
                  ))}
                </tr>
              ))}
          </tbody>
        );
      })}
    </table>
  );
}
