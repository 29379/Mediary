import { useEffect, useId, useRef, useState } from 'react';

import type { LibraryItem } from '../../shared/api/client.ts';
import { formatNumber } from './format.ts';

/** The PRIORITY SCORE as a button; clicking it shows how the score came about. */
export function ScoreBreakdown({ item }: { item: LibraryItem }) {
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLSpanElement>(null);
  const popoverId = useId();
  const b = item.breakdown;

  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
      }
    };
    const onPointer = (event: PointerEvent) => {
      if (!wrapper.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onPointer);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onPointer);
    };
  }, [open]);

  const estimated = b.length_estimated || b.priority_estimated;
  return (
    <span className="score" ref={wrapper}>
      <button
        type="button"
        className="score-button"
        aria-expanded={open}
        aria-controls={open ? popoverId : undefined}
        aria-label={`Score ${formatNumber(b.total)}, show breakdown`}
        onClick={() => {
          setOpen((value) => !value);
        }}
      >
        {formatNumber(b.total)}
        {estimated && <span className="estimated">?</span>}
      </button>
      {open && (
        <div
          id={popoverId}
          role="dialog"
          aria-label={`Score breakdown: ${item.title}`}
          className="popover"
        >
          <table className="breakdown">
            <tbody>
              <tr>
                <th scope="row">Length</th>
                <td>
                  {formatNumber(b.est_hours)} h{b.length_estimated && ' (median, ?)'}
                </td>
                <td>{formatNumber(b.length_term)}</td>
              </tr>
              <tr>
                <th scope="row">Priority</th>
                <td>
                  {b.priority}
                  {b.priority_estimated && ' (not set)'}
                </td>
                <td>{formatNumber(b.priority_term)}</td>
              </tr>
              <tr>
                <th scope="row">Owned</th>
                <td>{b.owned ? 'yes' : 'no'}</td>
                <td>{b.owned_term === 0 ? '0' : `−${formatNumber(b.owned_term)}`}</td>
              </tr>
              <tr className="breakdown-total">
                <th scope="row">Score</th>
                <td className="muted">lower = sooner</td>
                <td>{formatNumber(b.total)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </span>
  );
}
