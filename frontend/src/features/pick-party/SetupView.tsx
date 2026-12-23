import { useState } from 'react';

import type { Medium } from '../../shared/api/client.ts';
import { COVER_RATIO, MediumSelect } from '../library/index.ts';
import { searchKey } from '../library/librarySearch.ts';
import { WorkSearch } from '../quick-add/index.ts';
import { useCandidates, type PartyCandidate } from './pickPartyApi.ts';
import {
  addNewWork,
  draftFromHit,
  removeNewWork,
  setupProblem,
  toggleEntry,
  updateNewWork,
  type NewWorkDraft,
  type SetupDraft,
} from './setupDraft.ts';

function matches(candidate: PartyCandidate, query: string): boolean {
  const key = searchKey(query);
  return (
    key === '' ||
    searchKey(candidate.original_title).includes(key) ||
    searchKey(candidate.polish_title ?? '').includes(key)
  );
}

function NewWorkRow({
  work,
  onChange,
  onRemove,
}: {
  work: NewWorkDraft;
  onChange: (change: Partial<Pick<NewWorkDraft, 'choice' | 'priority'>>) => void;
  onRemove: () => void;
}) {
  const name = `choice-${work.key}`;
  return (
    <li className="pp-new-work">
      <strong>{work.title}</strong>
      {work.release_date && <span className="muted"> ({work.release_date.slice(0, 4)})</span>}
      <span className="pp-choice" role="radiogroup" aria-label={`After the party: ${work.title}`}>
        <label>
          <input
            type="radio"
            name={name}
            checked={work.choice === 'one_time'}
            onChange={() => onChange({ choice: 'one_time' })}
          />
          One-time
        </label>
        <label>
          <input
            type="radio"
            name={name}
            checked={work.choice === 'add_to_backlog'}
            onChange={() => onChange({ choice: 'add_to_backlog', priority: work.priority ?? 5 })}
          />
          Add to backlog with PRIORITY
        </label>
        <input
          type="number"
          min={1}
          max={10}
          aria-label={`PRIORITY of ${work.title}`}
          disabled={work.choice !== 'add_to_backlog'}
          value={work.priority ?? ''}
          onChange={(event) => {
            const value = Number.parseInt(event.target.value, 10);
            onChange({ priority: Number.isNaN(value) ? null : Math.min(10, Math.max(1, value)) });
          }}
        />
      </span>
      <button type="button" className="link-button" onClick={onRemove}>
        Remove
      </button>
    </li>
  );
}

/** The owner's setup: a MEDIUM, ticked Backlog + Paused entries and new works found by search. */
export function SetupView({
  medium,
  onMedium,
  draft,
  onDraft,
  startLabel,
  onStart,
  busy,
  error,
}: {
  medium: Medium;
  onMedium: ((medium: Medium) => void) | null; // null: fixed (a new set of a running party)
  draft: SetupDraft;
  onDraft: (draft: SetupDraft) => void;
  startLabel: string;
  onStart: () => void;
  busy: boolean;
  error: string | null;
}) {
  const candidates = useCandidates(medium);
  const [query, setQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const shown = (candidates.data ?? []).filter((c) => matches(c, query));
  const problem = setupProblem(draft);
  const ticked = new Set(draft.entryIds);
  const candidateIds = new Set((candidates.data ?? []).map((c) => c.entry_id));

  return (
    <section className="pp-setup" aria-label="Setup">
      <div className="pp-setup-head">
        <MediumSelect
          value={medium}
          disabled={onMedium === null}
          onChange={(next) => {
            onMedium?.(next);
            onDraft({ entryIds: [], newWorks: [] });
          }}
        />
        <input
          type="search"
          aria-label="Filter the list"
          placeholder="Filter…"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
          }}
        />
        <span className="muted">
          {draft.entryIds.length} ticked · {draft.newWorks.length} new
        </span>
      </div>

      {candidates.isPending && <p className="muted">Loading…</p>}
      {candidates.isError && (
        <p role="alert" className="error">
          {candidates.error.message}
        </p>
      )}
      {candidates.data && candidates.data.length === 0 && (
        <p className="muted">No released Backlog or Paused entries in this medium.</p>
      )}
      <ul className="pp-candidates" aria-label="Candidates">
        {shown.map((candidate) => (
          <li key={candidate.entry_id}>
            <label>
              <input
                type="checkbox"
                checked={ticked.has(candidate.entry_id)}
                onChange={() => onDraft(toggleEntry(draft, candidate.entry_id))}
              />
              <img
                src={candidate.thumb_url}
                alt=""
                style={{ aspectRatio: COVER_RATIO[medium] }}
                loading="lazy"
              />
              <span>
                {candidate.pinned && <span title="Pinned">📌 </span>}
                {candidate.title}
                {candidate.year !== null && <span className="muted"> ({candidate.year})</span>}
                {candidate.status === 'paused' && <span className="muted"> · paused</span>}
                {candidate.priority !== null && (
                  <span className="muted"> · PRIORITY {candidate.priority}</span>
                )}
              </span>
            </label>
          </li>
        ))}
      </ul>

      <h3>New works</h3>
      {draft.newWorks.length > 0 && (
        <ul className="pp-new-works" aria-label="New works">
          {draft.newWorks.map((work) => (
            <NewWorkRow
              key={work.key}
              work={work}
              onChange={(change) => onDraft(updateNewWork(draft, work.key, change))}
              onRemove={() => onDraft(removeNewWork(draft, work.key))}
            />
          ))}
        </ul>
      )}
      {searching ? (
        <WorkSearch
          medium={medium}
          label="Search a new work"
          action={(hit) => {
            if (hit.entry_id) {
              const entryId = hit.entry_id;
              return candidateIds.has(entryId) ? (
                <button
                  type="button"
                  disabled={ticked.has(entryId)}
                  onClick={() => onDraft(toggleEntry(draft, entryId))}
                >
                  {ticked.has(entryId) ? 'Ticked' : 'Tick it'}
                </button>
              ) : (
                <span className="muted">In your library</span>
              );
            }
            const work = draftFromHit(hit);
            const added = draft.newWorks.some((w) => w.key === work.key);
            return (
              <button
                type="button"
                disabled={added}
                onClick={() => onDraft(addNewWork(draft, work))}
              >
                {added ? 'Added' : 'Add'}
              </button>
            );
          }}
        />
      ) : (
        <button type="button" onClick={() => setSearching(true)}>
          Add a new work…
        </button>
      )}

      <div className="pp-start">
        <button
          type="button"
          className="primary"
          disabled={busy || problem !== null}
          onClick={onStart}
        >
          {busy ? 'Starting…' : startLabel}
        </button>
        {problem && <span className="muted">{problem}</span>}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
      </div>
    </section>
  );
}
