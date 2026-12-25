import { useState } from 'react';

import type { Medium, ReviewItem } from '../../shared/api/client.ts';
import { ENABLED_MEDIA, MediumSelect, mediumLabel } from '../library/index.ts';
import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { WorkSearch, hitLabel } from '../quick-add/index.ts';
import { enrichmentSummary, useEnrichmentRun, useResolve, useReviewItems } from './reviewApi.ts';
import {
  CONFLICT_FIELDS,
  conflictFields,
  hitAsCandidate,
  itemMedium,
  itemsOfMedium,
  type MediumFilter,
  payloadYear,
  primaryCandidate,
  readConflict,
  readMatch,
  scoreText,
  type ConflictField,
} from './reviewInfo.ts';
import { TidySessions } from './TidySessions.tsx';
import './import-review.css';

type Resolve = ReturnType<typeof useResolve>;

/** The "Show" filter is remembered in the browser, so it survives a trip to an entry. */
const FILTER_KEY = 'mediary.import-review.medium';
const FILTERS: readonly MediumFilter[] = ['all', ...ENABLED_MEDIA];

function MatchItem({ item, resolve }: { item: ReviewItem; resolve: Resolve }) {
  const [searching, setSearching] = useState(false);
  const medium = itemMedium(item.importer, item.payload);
  const send = (body: Parameters<Resolve['mutate']>[0]['body']) => {
    resolve.mutate({ itemId: item.id, body });
  };
  const busy = resolve.isPending;
  const candidates = item.candidates.map(readMatch);
  const primary = primaryCandidate(item.title, candidates);

  return (
    <>
      {item.candidates.length === 0 ? (
        <p className="muted">No candidates. Search by hand or keep it unmatched.</p>
      ) : (
        <ul className="hits" aria-label="Candidates">
          {candidates.map((candidate, index) => {
            const key = `${String(index)}-${candidate.source}`;
            return (
              <li key={key} className="hit">
                {candidate.coverUrl ? (
                  <img
                    src={candidate.coverUrl}
                    alt=""
                    loading="lazy"
                    referrerPolicy="no-referrer"
                  />
                ) : (
                  <span className="hit-no-cover" />
                )}
                <span className="hit-text">
                  <strong>{hitLabel(candidate)}</strong>
                  {candidate.polishTitle && <span className="muted">{candidate.polishTitle}</span>}
                  <span className="muted hit-sources">
                    {[candidate.source, candidate.kind, scoreText(candidate.score)]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                </span>
                <span className="hit-action">
                  {index === 0 ? (
                    <button
                      type="button"
                      className={primary === 0 ? 'primary' : undefined}
                      disabled={busy}
                      onClick={() => {
                        send({ action: 'confirm' });
                      }}
                    >
                      {candidate.kind === 'new entry' ? 'Keep as a separate game' : 'Confirm'}
                    </button>
                  ) : (
                    <button
                      type="button"
                      className={primary === index ? 'primary' : undefined}
                      disabled={busy}
                      onClick={() => {
                        send({ action: 'pick', candidate_index: index });
                      }}
                    >
                      Pick
                    </button>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      <div className="form-actions">
        {medium !== null && (
          <button
            type="button"
            aria-pressed={searching}
            onClick={() => {
              setSearching((open) => !open);
            }}
          >
            Search manually
          </button>
        )}
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            send({ action: 'keep_unmatched' });
          }}
        >
          Keep unmatched
        </button>
      </div>
      {searching && medium !== null && (
        <WorkSearch
          medium={medium}
          initialQuery={item.title}
          label={`Search for ${item.title}`}
          action={(hit) => (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                send({ action: 'pick', candidate: hitAsCandidate(hit) });
              }}
            >
              Use this
            </button>
          )}
        />
      )}
    </>
  );
}

function ConflictItem({ item, resolve }: { item: ReviewItem; resolve: Resolve }) {
  const [picks, setPicks] = useState<Partial<Record<ConflictField, number>>>({});
  const fields = conflictFields(picks);
  const values = item.candidates.map(readConflict);
  const busy = resolve.isPending;

  return (
    <>
      {CONFLICT_FIELDS.map((field) => (
        <fieldset key={field.key} className="conflict-field">
          <legend>{field.label} from</legend>
          {values.map((value, index) => (
            <label key={`${String(index)}-${value.source}`}>
              <input
                type="radio"
                name={`${item.id}-${field.key}`}
                checked={picks[field.key] === index}
                onChange={() => {
                  setPicks((before) => ({ ...before, [field.key]: index }));
                }}
              />
              {value.source}: {value.value}
            </label>
          ))}
        </fieldset>
      ))}
      <div className="form-actions">
        <button
          type="button"
          className="primary"
          disabled={busy || fields === null}
          onClick={() => {
            if (fields !== null) {
              resolve.mutate({ itemId: item.id, body: { action: 'pick', fields } });
            }
          }}
        >
          Apply
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            resolve.mutate({ itemId: item.id, body: { action: 'keep_unmatched' } });
          }}
        >
          Keep as is
        </button>
      </div>
    </>
  );
}

function ReviewCard({ item }: { item: ReviewItem }) {
  const resolve = useResolve();
  const year = payloadYear(item.payload);
  return (
    <article className="review-item" aria-label={item.title}>
      <h2>
        {item.title}
        {year !== null && <span className="muted"> ({String(year)})</span>}
      </h2>
      <p className="muted hint">
        {item.kind === 'match' ? 'Which work is this?' : 'The sources disagree.'} · from{' '}
        {item.importer}
      </p>
      {item.kind === 'match' ? (
        <MatchItem item={item} resolve={resolve} />
      ) : (
        <ConflictItem item={item} resolve={resolve} />
      )}
      {resolve.error && (
        <p role="alert" className="error">
          {resolve.error.message}
        </p>
      )}
    </article>
  );
}

function EnrichmentBar() {
  const run = useEnrichmentRun();
  const [medium, setMedium] = useState<Medium>('game');
  const summary = run.result ? enrichmentSummary(run.result.result) : null;
  return (
    <div className="enrichment-bar">
      <MediumSelect
        value={medium}
        onChange={setMedium}
        label="Enrich medium"
        disabled={run.running}
      />
      <button
        type="button"
        disabled={run.running}
        onClick={() => {
          run.start(medium);
        }}
      >
        Run enrichment now
      </button>
      <span className="muted hint">
        {run.running
          ? `Running… ${run.job?.message ?? ''}`
          : 'Decisions on matches are applied on the next enrichment run.'}
      </span>
      {summary && <span role="status">Enrichment done: {summary}</span>}
      {run.error && (
        <span role="alert" className="error">
          {run.error.message}
        </span>
      )}
    </div>
  );
}

/**
 * IMPORT REVIEW (README §7): matches and conflicts the importers could not settle. Confirm the
 * proposal, pick another candidate, search by hand or keep it unmatched; for a conflict, pick
 * which value fills each rating. Decided items leave the list. Below them, "Sessions to tidy"
 * gives finished / dropped sessions a PERIOD and splits UNSPLIT ratings in bulk.
 */
export function ImportReviewPage() {
  const items = useReviewItems();
  const [filter, setFilter] = useStoredState<MediumFilter>(FILTER_KEY, 'all', FILTERS);
  const shown = items.data ? itemsOfMedium(items.data, filter) : undefined;
  return (
    <section className="page import-review">
      <h1>Import review</h1>
      <EnrichmentBar />
      <label className="review-filter">
        Show{' '}
        <select
          aria-label="Show medium"
          value={filter}
          onChange={(event) => {
            setFilter(event.target.value as MediumFilter);
          }}
        >
          <option value="all">All media</option>
          {ENABLED_MEDIA.map((medium) => (
            <option key={medium} value={medium}>
              {mediumLabel(medium)}
            </option>
          ))}
        </select>
      </label>
      {items.isPending && <p className="muted">Loading…</p>}
      {items.isError && (
        <p role="alert" className="error">
          Couldn't load the review queue: {items.error.message}
        </p>
      )}
      {shown && (
        <p className="muted">
          {shown.length === 0 ? 'Nothing to review.' : `${String(shown.length)} to review`}
        </p>
      )}
      {shown?.map((item) => (
        <ReviewCard key={item.id} item={item} />
      ))}
      <TidySessions filter={filter} />
    </section>
  );
}
