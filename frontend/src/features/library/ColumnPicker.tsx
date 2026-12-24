import { useCallback, useId, useRef, useState } from 'react';

import { useDismiss } from '../../shared/ui/useDismiss.ts';
import type { Medium } from '../../shared/api/client.ts';
import { REQUIRED_COLUMN, availableColumnIds, columnLabel, type ColumnId } from './columns.ts';
import { moveColumn, toggleColumn } from './columnState.ts';

/** Show, hide and reorder table columns. Shown columns come first, in table order. */
export function ColumnPicker({
  medium,
  columns,
  onChange,
}: {
  medium: Medium;
  columns: readonly ColumnId[];
  onChange: (columns: readonly ColumnId[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const close = useCallback(() => {
    setOpen(false);
  }, []);
  useDismiss(open, wrapper, close);

  const hidden = availableColumnIds(medium).filter((id) => !columns.includes(id));
  const ordered = [...columns, ...hidden];

  return (
    <div className="menu" ref={wrapper}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => {
          setOpen((value) => !value);
        }}
      >
        Columns
      </button>
      {open && (
        <div id={panelId} role="dialog" aria-label="Columns" className="popover menu-panel">
          <ul className="column-list">
            {ordered.map((id) => {
              const shown = columns.includes(id);
              const index = columns.indexOf(id);
              const label = columnLabel(id, medium);
              return (
                <li key={id} className="column-item">
                  <label>
                    <input
                      type="checkbox"
                      checked={shown}
                      disabled={id === REQUIRED_COLUMN}
                      onChange={() => {
                        onChange(toggleColumn(columns, id));
                      }}
                    />{' '}
                    {label}
                  </label>
                  {shown && (
                    <span className="column-move">
                      <button
                        type="button"
                        aria-label={`Move ${label} up`}
                        disabled={index === 0}
                        onClick={() => {
                          onChange(moveColumn(columns, id, -1));
                        }}
                      >
                        ↑
                      </button>
                      <button
                        type="button"
                        aria-label={`Move ${label} down`}
                        disabled={index === columns.length - 1}
                        onClick={() => {
                          onChange(moveColumn(columns, id, 1));
                        }}
                      >
                        ↓
                      </button>
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
