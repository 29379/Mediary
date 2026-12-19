// Inline edits in the library table (priority, status, ratings, pins). Each change is sent at once;
// the table refetches and re-sorts.
import type { LibraryItem, Status } from '../../shared/api/client.ts';
import { NONE, PRIORITY_VALUES, STATUS_LABELS } from './format.ts';
import { HalfStarInput } from '../entry/HalfStarInput.tsx';
import type { RatingField, RowActions } from './libraryApi.ts';

const STATUSES = Object.keys(STATUS_LABELS) as Status[];

export function PrioritySelect({ item, actions }: { item: LibraryItem; actions: RowActions }) {
  return (
    <select
      className="inline-select"
      aria-label={`Priority of ${item.title}`}
      value={item.priority === null ? '' : String(item.priority)}
      disabled={actions.pending}
      onChange={(event) => {
        const value = event.target.value;
        actions.setPriority(item, value === '' ? null : Number(value));
      }}
    >
      <option value="">{NONE}</option>
      {PRIORITY_VALUES.map((value) => (
        <option key={value} value={String(value)}>
          {value}
        </option>
      ))}
    </select>
  );
}

export function StatusSelect({ item, actions }: { item: LibraryItem; actions: RowActions }) {
  return (
    <select
      className="inline-select"
      aria-label={`Status of ${item.title}`}
      value={item.status}
      disabled={actions.pending}
      onChange={(event) => {
        actions.setStatus(item, event.target.value as Status);
      }}
    >
      {STATUSES.map((status) => (
        <option key={status} value={status}>
          {STATUS_LABELS[status]}
        </option>
      ))}
    </select>
  );
}

const RATING_LABELS: Record<RatingField, string> = { quality: 'Quality', enjoyment: 'Enjoyment' };

/** Half-star rating of the session the row shows (S13.3); an UNSPLIT score keeps its `*`. */
export function RatingInput({
  item,
  field,
  actions,
}: {
  item: LibraryItem;
  field: RatingField;
  actions: RowActions;
}) {
  return (
    <span className={`inline-stars${item.unsplit ? ' unsplit' : ''}`}>
      <HalfStarInput
        label={`${RATING_LABELS[field]} of ${item.title}`}
        value={item[field]}
        onChange={(stars) => {
          if (!actions.pending) {
            actions.setRating(item, field, stars);
          }
        }}
      />
      {item.unsplit && (
        <span className="muted" title="Imported score, not split into quality and enjoyment yet">
          *
        </span>
      )}
    </span>
  );
}

export function PinButton({ item, actions }: { item: LibraryItem; actions: RowActions }) {
  const pinned = item.pin_position !== null;
  return (
    <button
      type="button"
      className={`pin-button${pinned ? ' pinned' : ''}`}
      aria-pressed={pinned}
      aria-label={`${pinned ? 'Unpin' : 'Pin'} ${item.title}`}
      title={pinned ? 'Unpin' : 'Pin to the top of its group'}
      disabled={actions.pending}
      onClick={(event) => {
        event.stopPropagation();
        actions.togglePin(item);
      }}
    >
      📌
    </button>
  );
}
