import type { LibraryGroup } from '../../shared/api/client.ts';
import { Cover, EntryLink, HofBadges } from './cells.tsx';
import { STATUS_LABELS, formatYear } from './format.ts';
import { movedHint } from './deferredOrder.ts';
import { GroupHeader } from './GroupHeader.tsx';
import type { GroupCollapse } from './useCollapsedGroups.ts';

/** Cover tiles per group (the grid layout of a VIEW). */
export function LibraryGrid({
  groups,
  collapse,
  moved,
}: {
  groups: readonly LibraryGroup[];
  collapse: GroupCollapse;
  moved?: ReadonlyMap<string, string | null> | undefined;
}) {
  return (
    <div className="library-grid">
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
              <ul className="tiles">
                {group.items.map((item) => (
                  <li
                    key={item.entry_id}
                    className={moved?.has(item.entry_id) ? 'tile moved' : 'tile'}
                    title={
                      moved?.has(item.entry_id)
                        ? movedHint(moved.get(item.entry_id) ?? null)
                        : undefined
                    }
                  >
                    <Cover item={item} kind="tile" />
                    <div className="tile-badges">
                      <HofBadges item={item} />
                    </div>
                    <div className="tile-title" title={item.title}>
                      <EntryLink item={item} />
                    </div>
                    <div className="tile-meta muted">
                      {formatYear(item)} · {STATUS_LABELS[item.status]}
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
