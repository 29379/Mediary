import type { LibraryItem } from '../../shared/api/client.ts';
import { HofBadges, Rating, TitleCell } from './cells.tsx';
import type { ColumnId } from './columns.ts';
import { PrioritySelect, RatingInput, StatusSelect } from './EditableCells.tsx';
import {
  NONE,
  STATUS_LABELS,
  formatLength,
  formatNumber,
  formatProgress,
  formatStars,
  formatYear,
  wantSummary,
} from './format.ts';
import type { RowActions } from './libraryApi.ts';
import { NoteCell } from './NoteCell.tsx';
import { ScoreBreakdown } from './ScoreBreakdown.tsx';

/** One column's value for one item; with `actions`, priority, status and ratings are editable. */
export function ColumnCell({
  id,
  item,
  actions,
}: {
  id: ColumnId;
  item: LibraryItem;
  actions?: RowActions | undefined;
}) {
  switch (id) {
    case 'title':
      return <TitleCell item={item} actions={actions} />;
    case 'year':
      return formatYear(item);
    case 'platform':
      return item.platform ?? NONE;
    case 'want':
      return wantSummary(item.want_lines);
    case 'creator':
      return item.creators.length > 0 ? item.creators.join(', ') : NONE;
    case 'parts':
      return item.parts === null ? NONE : String(item.parts);
    case 'sections':
      return item.sections === null ? NONE : String(item.sections);
    case 'progress':
      return formatProgress(item);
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
      if (actions) {
        return <PrioritySelect item={item} actions={actions} />;
      }
      return item.priority === null ? NONE : String(item.priority);
    case 'score':
      return <ScoreBreakdown item={item} />;
    case 'status':
      return actions ? <StatusSelect item={item} actions={actions} /> : STATUS_LABELS[item.status];
    case 'quality':
    case 'enjoyment':
      return actions ? (
        <RatingInput item={item} field={id} actions={actions} />
      ) : (
        <Rating value={formatStars(item[id])} unsplit={item.unsplit} />
      );
    case 'hof':
      return <HofBadges item={item} />;
    case 'note':
      return item.note_excerpt ? <NoteCell item={item} /> : NONE;
  }
}
