import { Link } from 'react-router';

import type { LibraryItem } from '../../shared/api/client.ts';
import { COVER_RATIO } from './media.ts';
import { PinButton } from './EditableCells.tsx';
import { secondaryTitle } from './format.ts';
import type { RowActions } from './libraryApi.ts';

export function Cover({ item, kind }: { item: LibraryItem; kind: 'thumb' | 'tile' }) {
  return (
    <img
      className={`cover cover-${kind}`}
      src={item.cover[kind]}
      alt=""
      loading="lazy"
      decoding="async"
      style={{ aspectRatio: COVER_RATIO[item.medium] }}
    />
  );
}

export function HofBadges({ item }: { item: LibraryItem }) {
  return (
    <>
      {item.all_time && (
        <span className="badge badge-all-time" title="All-time list" aria-label="All-time list">
          🏆
        </span>
      )}
      {item.period_favourite && (
        <span
          className="badge badge-favourite"
          title="Period favourite"
          aria-label="Period favourite"
        >
          ❤️
        </span>
      )}
      {item.hidden_from_friends && (
        <span
          className="badge badge-hidden"
          title="Hidden from export"
          aria-label="Hidden from export"
        >
          🔒
        </span>
      )}
    </>
  );
}

/** The title, linking to the entry page. */
export function EntryLink({ item }: { item: LibraryItem }) {
  return (
    <Link className="title-link" to={`/entries/${item.entry_id}`}>
      {item.title}
    </Link>
  );
}

export function TitleCell({
  item,
  actions,
}: {
  item: LibraryItem;
  actions?: RowActions | undefined;
}) {
  const other = secondaryTitle(item);
  const pinned = item.pin_position !== null;
  return (
    // The pin sits beside both title lines, so the original and Polish titles line up
    // (global observation 4, beta round).
    <span className="title-cell">
      {actions ? (
        <PinButton item={item} actions={actions} />
      ) : (
        pinned && (
          <span className="pin" title="Pinned" aria-label="Pinned">
            📌
          </span>
        )
      )}
      <span className="title-texts">
        <span className="title">
          <EntryLink item={item} />
        </span>
        {other && <span className="title-secondary muted">{other}</span>}
      </span>
    </span>
  );
}

export function Rating({ value, unsplit }: { value: string; unsplit: boolean }) {
  return unsplit ? (
    <span className="unsplit" title="Imported score, not split into quality and enjoyment yet">
      {value}
      <span className="muted">*</span>
    </span>
  ) : (
    value
  );
}
