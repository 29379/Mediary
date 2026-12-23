import { Link } from 'react-router';

import type { DashItem, Medium } from '../../shared/api/client.ts';
import { COVER_RATIO, formatNumber } from '../library/index.ts';
import { itemLabel } from './chartOptions.ts';
import { useEntryLinks } from './entryLinks.ts';

function ratingLine(item: DashItem): string | null {
  if (item.quality === null && item.enjoyment === null) {
    return null;
  }
  const stars = (value: number | null) => (value === null ? '–' : `${formatNumber(value)}★`);
  const line = `Q ${stars(item.quality)} · E ${stars(item.enjoyment)}`;
  return item.unsplit ? `${line} *` : line;
}

/** One ENTRY as a cover tile linking to its page, with HALL OF FAME badges and its ratings. */
export function ItemTile({
  item,
  medium,
  rank,
  note,
}: {
  item: DashItem;
  medium: Medium;
  rank?: number;
  note?: string | undefined;
}) {
  const ratings = ratingLine(item);
  const links = useEntryLinks();
  const body = (
    <>
      <img
        className="dash-cover"
        src={item.cover.tile}
        alt=""
        loading="lazy"
        decoding="async"
        style={{ aspectRatio: COVER_RATIO[medium] }}
      />
      {rank !== undefined && <span className="dash-rank">{rank}</span>}
      {item.tier && (
        <span
          className="dash-tier"
          aria-label={item.tier === 'all_time' ? 'All-time list' : 'Period favourite'}
        >
          {item.tier === 'all_time' ? '🏆' : '❤️'}
        </span>
      )}
      <span className="dash-tile-title">{item.title}</span>
    </>
  );
  return (
    <li className="dash-tile">
      {links ? (
        <Link to={`/entries/${item.entry_id}`} className="dash-tile-link" title={itemLabel(item)}>
          {body}
        </Link>
      ) : (
        <span className="dash-tile-link" title={itemLabel(item)}>
          {body}
        </span>
      )}
      <span className="dash-tile-meta muted">
        {[item.release_year, ratings, note]
          .filter((part) => part !== null && part !== undefined)
          .join(' · ')}
      </span>
    </li>
  );
}

export function ItemTiles({
  items,
  medium,
  ranked = false,
  empty,
  note,
}: {
  items: readonly DashItem[];
  medium: Medium;
  ranked?: boolean;
  empty: string;
  note?: (item: DashItem) => string | undefined;
}) {
  if (items.length === 0) {
    return <p className="muted">{empty}</p>;
  }
  return (
    <ol className="dash-tiles">
      {items.map((item, i) => (
        <ItemTile
          key={`${item.entry_id}:${item.session_id ?? ''}`}
          item={item}
          medium={medium}
          {...(ranked ? { rank: i + 1 } : {})}
          note={note?.(item)}
        />
      ))}
    </ol>
  );
}
