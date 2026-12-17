import type { LibraryGroup } from '../../shared/api/client.ts';
import { Cover, HofBadges, TitleCell } from './cells.tsx';
import { ColumnCell } from './ColumnCell.tsx';
import { COLUMNS, COMPACT_FIELDS } from './columns.ts';
import { GroupHeader } from './GroupHeader.tsx';
import type { GroupCollapse } from './useCollapsedGroups.ts';

/** Phone rows: cover + title + 3 fields. */
export function CompactList({
  groups,
  collapse,
}: {
  groups: readonly LibraryGroup[];
  collapse: GroupCollapse;
}) {
  return (
    <div className="compact-list">
      {groups.map((group) => {
        const collapsed = collapse.isCollapsed(group.key);
        return (
          <section key={group.key} className="group" aria-label={group.label}>
            <GroupHeader
              label={group.label}
              count={group.count}
              collapsed={collapsed}
              onToggle={() => {
                collapse.toggle(group.key);
              }}
            />
            {!collapsed && (
              <ul className="compact-rows">
                {group.items.map((item) => (
                  <li key={item.entry_id} className="compact-row">
                    <Cover item={item} kind="thumb" />
                    <div className="compact-body">
                      <div className="compact-title">
                        <TitleCell item={item} />
                        <HofBadges item={item} />
                      </div>
                      <div className="compact-fields">
                        {COMPACT_FIELDS.map((id) => (
                          <span key={id} className="compact-field">
                            <span className="muted">{COLUMNS[id].label}</span>{' '}
                            <ColumnCell id={id} item={item} />
                          </span>
                        ))}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
