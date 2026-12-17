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

import type { LibraryGroup, LibraryItem } from '../../shared/api/client.ts';
import { Cover } from './cells.tsx';
import { ColumnCell } from './ColumnCell.tsx';
import { COLUMNS, type ColumnId } from './columns.ts';
import { GroupHeader } from './GroupHeader.tsx';
import type { RowActions } from './libraryApi.ts';
import { pinnedIds, reorderPins } from './pins.ts';
import type { GroupCollapse } from './useCollapsedGroups.ts';

export interface RowSelection {
  readonly selectedId: string | null;
  readonly onSelect: (item: LibraryItem) => void;
}

interface RowProps {
  readonly item: LibraryItem;
  readonly columns: readonly ColumnId[];
  readonly actions: RowActions | undefined;
  readonly selection: RowSelection | undefined;
}

function rowClass(item: LibraryItem, selection: RowSelection | undefined): string {
  return selection?.selectedId === item.entry_id ? 'item-row selected' : 'item-row';
}

function Cells({ item, columns, actions }: Omit<RowProps, 'selection'>) {
  return (
    <>
      <td className="col-cover">
        <Cover item={item} kind="thumb" />
      </td>
      {columns.map((id) => (
        <td key={id} className={`col-${id}${COLUMNS[id].numeric ? ' numeric' : ''}`}>
          <ColumnCell id={id} item={item} actions={actions} />
        </td>
      ))}
    </>
  );
}

function PlainRow({ item, columns, actions, selection }: RowProps) {
  return (
    <tr
      className={rowClass(item, selection)}
      onClick={() => {
        selection?.onSelect(item);
      }}
    >
      {actions && <td className="col-drag" />}
      <Cells item={item} columns={columns} actions={actions} />
    </tr>
  );
}

/** A pinned row: it can be dragged by its handle within its group. */
function PinnedRow({ item, columns, actions, selection }: RowProps) {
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
      className={`${rowClass(item, selection)}${isDragging ? ' dragging' : ''}`}
      style={{ transform: CSS.Translate.toString(transform), transition }}
      onClick={() => {
        selection?.onSelect(item);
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
      <Cells item={item} columns={columns} actions={actions} />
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
  columns,
  groups,
  collapse,
  actions,
  selection,
}: {
  columns: readonly ColumnId[];
  groups: readonly LibraryGroup[];
  collapse: GroupCollapse;
  actions?: RowActions | undefined;
  selection?: RowSelection | undefined;
}) {
  const span = columns.length + (actions ? 2 : 1);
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
            <th scope="col" className="col-cover">
              <span className="visually-hidden">Cover</span>
            </th>
            {columns.map((id) => (
              <th key={id} scope="col" className={COLUMNS[id].numeric ? 'numeric' : undefined}>
                {COLUMNS[id].label}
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
                        columns={columns}
                        actions={actions}
                        selection={selection}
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
