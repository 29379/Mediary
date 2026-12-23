import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import type { ReactNode } from 'react';

import type { LibraryGroup, LibraryItem, Medium } from '../../shared/api/client.ts';
import { Cover } from './cells.tsx';
import { ColumnCell } from './ColumnCell.tsx';
import { COLUMNS, columnLabel, type ColumnId } from './columns.ts';
import { movedHint } from './deferredOrder.ts';
import { GroupHeader } from './GroupHeader.tsx';
import type { RowActions } from './libraryApi.ts';
import { pinnedIds, reorderPins } from './pins.ts';
import type { GroupCollapse } from './useCollapsedGroups.ts';

export interface RowSelection {
  readonly selectedId: string | null;
  readonly onSelect?: (item: LibraryItem) => void;
}

/** Multi-select for bulk actions (a checkbox per row). */
export interface RowChecks {
  readonly checked: ReadonlySet<string>;
  readonly toggle: (entryId: string) => void;
}

interface RowProps {
  readonly item: LibraryItem;
  /** Held out of place until Re-sort: the group it then goes to, or null for the same one;
   * undefined when the row is where the sort puts it. */
  readonly moved: string | null | undefined;
  readonly columns: readonly ColumnId[];
  readonly actions: RowActions | undefined;
  readonly selection: RowSelection | undefined;
  readonly checks: RowChecks | undefined;
}

function rowClass(
  item: LibraryItem,
  selection: RowSelection | undefined,
  moved: string | null | undefined,
): string {
  const selected = selection?.selectedId === item.entry_id ? ' selected' : '';
  return `item-row${selected}${moved !== undefined ? ' moved' : ''}`;
}

function Cells({ item, moved, columns, actions, checks }: Omit<RowProps, 'selection'>) {
  return (
    <>
      {checks && (
        <td className="col-check">
          <input
            type="checkbox"
            aria-label={`Select ${item.title}`}
            checked={checks.checked.has(item.entry_id)}
            onClick={(event) => {
              event.stopPropagation();
            }}
            onChange={() => {
              checks.toggle(item.entry_id);
            }}
          />
        </td>
      )}
      <td className="col-cover">
        <Cover item={item} kind="thumb" />
        {typeof moved === 'string' && <span className="moved-badge">→ {moved}</span>}
      </td>
      {columns.map((id) => (
        <td key={id} className={`col-${id}${COLUMNS[id].numeric ? ' numeric' : ''}`}>
          <ColumnCell id={id} item={item} actions={actions} />
        </td>
      ))}
    </>
  );
}

function PlainRow({ item, moved, columns, actions, selection, checks }: RowProps) {
  return (
    <tr
      className={rowClass(item, selection, moved)}
      title={moved !== undefined ? movedHint(moved) : undefined}
      onClick={() => {
        selection?.onSelect?.(item);
      }}
    >
      {actions && <td className="col-drag" />}
      <Cells item={item} moved={moved} columns={columns} actions={actions} checks={checks} />
    </tr>
  );
}

/** A pinned row: it can be dragged by its handle within its group. */
function PinnedRow({ item, moved, columns, actions, selection, checks }: RowProps) {
  const {
    attributes,
    listeners,
    setNodeRef,
    setActivatorNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: item.entry_id });
  return (
    <tr
      ref={setNodeRef}
      className={`${rowClass(item, selection, moved)}${isDragging ? ' dragging' : ''}`}
      title={moved !== undefined ? movedHint(moved) : undefined}
      style={{ transform: CSS.Translate.toString(transform), transition }}
      onClick={() => {
        selection?.onSelect?.(item);
      }}
    >
      <td className="col-drag">
        <button
          type="button"
          className="drag-handle"
          ref={setActivatorNodeRef}
          aria-label={`Drag ${item.title}`}
          {...attributes}
          {...listeners}
        >
          ⠿
        </button>
      </td>
      <Cells item={item} moved={moved} columns={columns} actions={actions} checks={checks} />
    </tr>
  );
}

function PinDnd({
  groups,
  actions,
  children,
}: {
  groups: readonly LibraryGroup[];
  actions: RowActions | undefined;
  children: ReactNode;
}) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  if (!actions) {
    return children;
  }
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over) {
      return;
    }
    for (const group of groups) {
      const next = reorderPins(pinnedIds(group), String(active.id), String(over.id));
      if (next) {
        actions.reorderPins(group.key, next);
        return;
      }
    }
  };
  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
      {children}
    </DndContext>
  );
}

export function LibraryTable({
  medium,
  columns,
  groups,
  collapse,
  actions,
  selection,
  checks,
  moved,
}: {
  medium: Medium;
  columns: readonly ColumnId[];
  groups: readonly LibraryGroup[];
  collapse: GroupCollapse;
  actions?: RowActions | undefined;
  selection?: RowSelection | undefined;
  checks?: RowChecks | undefined;
  moved?: ReadonlyMap<string, string | null> | undefined;
}) {
  const span = columns.length + (actions ? 2 : 1) + (checks ? 1 : 0);
  return (
    <PinDnd groups={groups} actions={actions}>
      <table className="library-table">
        <thead>
          <tr>
            {actions && (
              <th scope="col" className="col-drag">
                <span className="visually-hidden">Reorder</span>
              </th>
            )}
            {checks && (
              <th scope="col" className="col-check">
                <span className="visually-hidden">Select</span>
              </th>
            )}
            <th scope="col" className="col-cover">
              <span className="visually-hidden">Cover</span>
            </th>
            {columns.map((id) => (
              <th
                key={id}
                scope="col"
                className={`col-${id}${COLUMNS[id].numeric ? ' numeric' : ''}`}
              >
                {columnLabel(id, medium)}
              </th>
            ))}
          </tr>
        </thead>
        {groups.map((group) => {
          const collapsed = collapse.isCollapsed(group.key);
          const pinned = pinnedIds(group);
          return (
            <tbody key={group.key} className="group">
              <tr className="group-row">
                <th scope="rowgroup" colSpan={span}>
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
              {!collapsed && (
                <SortableContext items={[...pinned]} strategy={verticalListSortingStrategy}>
                  {group.items.map((item) => {
                    const Row = actions && item.pin_position !== null ? PinnedRow : PlainRow;
                    return (
                      <Row
                        key={item.entry_id}
                        item={item}
                        moved={
                          moved?.has(item.entry_id) ? (moved.get(item.entry_id) ?? null) : undefined
                        }
                        columns={columns}
                        actions={actions}
                        selection={selection}
                        checks={checks}
                      />
                    );
                  })}
                </SortableContext>
              )}
            </tbody>
          );
        })}
      </table>
    </PinDnd>
  );
}
