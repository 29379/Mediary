import type { EntryOut } from '../../shared/api/client.ts';
import {
  COVER_RATIO,
  NONE,
  PRIORITY_VALUES,
  STATUS_LABELS,
  wantSummary,
} from '../library/index.ts';
import { StarsDisplay } from './HalfStarInput.tsx';
import { newestFirst } from './sessionDraft.ts';

function coverUrl(entry: EntryOut): string {
  const current = entry.covers.find((cover) => cover.current && !cover.rejected);
  return current?.files?.full ?? entry.cover.tile;
}

function secondaryTitle(entry: EntryOut): string | null {
  const { title, original_title: original, polish_title: polish } = entry.work;
  const other = title === original ? polish : original;
  return other && other !== title ? other : null;
}

function ownership(entry: EntryOut): string {
  if (entry.copies.length > 0) {
    return entry.copies.map((copy) => `${copy.platform_name} (${copy.format})`).join(', ');
  }
  return entry.want_lines.length === 0
    ? 'Not owned'
    : `Not owned · want ${wantSummary(
        entry.want_lines.map((line) => ({ platform: line.platform_name, format: line.format })),
      )}`;
}

type ProtectionValue = 'default' | 'on' | 'off';

/** The select's value for the entry's own switch (stage 48). */
function protectionValue(flag: boolean | null): ProtectionValue {
  if (flag === null) return 'default';
  return flag ? 'on' : 'off';
}

function protectionOf(value: string): boolean | null {
  if (value === 'on') return true;
  if (value === 'off') return false;
  return null;
}

function defaultLabel(entry: EntryOut): string {
  if (entry.protected !== null) return 'Medium default';
  return entry.protected_effective
    ? 'Medium default (protected)'
    : 'Medium default (not protected)';
}

export interface HeaderActions {
  readonly setPriority: (priority: number | null) => void;
  readonly toggleAllTime: () => void;
  readonly askDelete: () => void;
  readonly askMerge: () => void;
  /** VISIBILITY (stage 40): leave the entry out of the FRIENDS FILE. */
  readonly setHidden: (hidden: boolean) => void;
  /** PROTECTED (stage 48): the entry's own switch; null = follow its MEDIUM's default. */
  readonly setProtected: (value: boolean | null) => void;
  readonly pending: boolean;
}

/** Cover, titles (preference order), year, platform / copies, HoF badges, ratings, status, priority. */
export function EntryHeader({ entry, actions }: { entry: EntryOut; actions: HeaderActions }) {
  const other = secondaryTitle(entry);
  const year = entry.work.release_date?.slice(0, 4) ?? null;
  const platform = newestFirst(entry.sessions).find((s) => s.platform_name)?.platform_name;
  const { hof } = entry;
  return (
    <header className="entry-header">
      <img
        className="entry-cover"
        src={coverUrl(entry)}
        alt={`Cover of ${entry.work.title}`}
        style={{ aspectRatio: COVER_RATIO[entry.work.medium] }}
      />
      <div className="entry-summary">
        <h1>
          {entry.work.title}
          {year && <span className="entry-year muted"> ({year})</span>}
        </h1>
        {other && <p className="entry-secondary muted">{other}</p>}
        <div className="entry-badges">
          {hof.all_time && (
            <span className="hof-badge all-time">
              🏆 All-time
              {hof.all_time_position !== null && ` #${String(hof.all_time_position + 1)}`}
            </span>
          )}
          {hof.period_favourites.map((favourite) => (
            <span key={favourite.period_id} className="hof-badge favourite">
              ❤️ {favourite.period_name}
            </span>
          ))}
          {entry.protected_effective && (
            <span
              className="hof-badge protected"
              title="No enrichment, refresh, import or bulk cover job changes this entry"
            >
              🛡 Protected
            </span>
          )}
        </div>
        <dl className="entry-facts">
          <div>
            <dt>Status</dt>
            <dd>{STATUS_LABELS[entry.status]}</dd>
          </div>
          <div>
            <dt>Quality</dt>
            <dd>
              <StarsDisplay label="Quality" value={entry.quality} />
              {entry.unsplit && (
                <span className="muted" title="Imported score, not split yet">
                  *
                </span>
              )}
            </dd>
          </div>
          <div>
            <dt>Enjoyment</dt>
            <dd>
              <StarsDisplay label="Enjoyment" value={entry.enjoyment} />
              {entry.unsplit && (
                <span className="muted" title="Imported score, not split yet">
                  *
                </span>
              )}
            </dd>
          </div>
          <div>
            <dt>Played on</dt>
            <dd>{platform ?? NONE}</dd>
          </div>
          <div>
            <dt>Copies</dt>
            <dd>{ownership(entry)}</dd>
          </div>
          <div>
            <dt>
              <label htmlFor="entry-priority">Priority</label>
            </dt>
            <dd>
              <select
                id="entry-priority"
                value={entry.priority ?? ''}
                disabled={actions.pending}
                onChange={(event) => {
                  actions.setPriority(event.target.value ? Number(event.target.value) : null);
                }}
              >
                <option value="">{NONE}</option>
                {PRIORITY_VALUES.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </dd>
          </div>
        </dl>
        <label className="entry-hidden">
          <input
            type="checkbox"
            checked={entry.hidden_from_friends}
            disabled={actions.pending}
            onChange={(event) => {
              actions.setHidden(event.target.checked);
            }}
          />{' '}
          Hide from export
        </label>
        <label className="entry-protection">
          Protection{' '}
          <select
            aria-label="Protection"
            value={protectionValue(entry.protected)}
            disabled={actions.pending}
            onChange={(event) => {
              actions.setProtected(protectionOf(event.target.value));
            }}
          >
            <option value="default">{defaultLabel(entry)}</option>
            <option value="on">Protected</option>
            <option value="off">Not protected</option>
          </select>
        </label>
        <div className="form-actions">
          <button
            type="button"
            aria-pressed={hof.all_time}
            disabled={actions.pending}
            onClick={actions.toggleAllTime}
          >
            {hof.all_time ? 'Remove from 🏆' : 'Add to 🏆'}
          </button>
          <button type="button" disabled={actions.pending} onClick={actions.askMerge}>
            Merge into…
          </button>
          <button
            type="button"
            className="danger"
            disabled={actions.pending}
            onClick={actions.askDelete}
          >
            Delete entry…
          </button>
        </div>
      </div>
    </header>
  );
}
