import type { LibraryItem } from '../../shared/api/client.ts';
import { HofBadges, Rating, TitleCell } from './cells.tsx';
import type { ColumnId } from './columns.ts';
import {
  NONE,
  STATUS_LABELS,
  formatLength,
  formatNumber,
  formatStars,
  formatYear,
} from './format.ts';
import { ScoreBreakdown } from './ScoreBreakdown.tsx';

/** One column's value for one item. */
export function ColumnCell({ id, item }: { id: ColumnId; item: LibraryItem }) {
  switch (id) {
    case 'title':
      return <TitleCell item={item} />;
    case 'year':
      return formatYear(item);
    case 'platform':
      return item.platform ?? NONE;
    case 'length':
      return item.length === null ? (
        <span
          className="muted"
          title={`Unknown; the score uses ${formatNumber(item.breakdown.est_hours)} h`}
        >
          ?
        </span>
      ) : (
        formatLength(item)
      );
    case 'priority':
      return item.priority === null ? NONE : String(item.priority);
    case 'score':
      return <ScoreBreakdown item={item} />;
    case 'status':
      return STATUS_LABELS[item.status];
    case 'quality':
      return <Rating value={formatStars(item.quality)} unsplit={item.unsplit} />;
    case 'enjoyment':
      return <Rating value={formatStars(item.enjoyment)} unsplit={item.unsplit} />;
    case 'hof':
      return <HofBadges item={item} />;
    case 'note':
      return item.note_excerpt ? (
        <span className="note" title={item.note_excerpt}>
          {item.note_excerpt}
        </span>
      ) : (
        NONE
      );
  }
}
