import { useState } from 'react';
import { Link } from 'react-router';

import {
  ApiError,
  type Medium,
  type QuickAddOut,
  type SearchHit,
} from '../../shared/api/client.ts';
import { useCurrentMedium } from '../../shared/ui/currentMedium.ts';
import { HalfStarInput } from '../entry/index.ts';
import { MEDIUM_CHIPS, PRIORITY_VALUES, STATUS_LABELS } from '../library/index.ts';
import { coverMessage, useFollowUp, useQuickAdd } from './quickAddApi.ts';
import {
  DONE_STATUSES,
  formProblems,
  MANUAL_EXTRAS,
  hitLabel,
  quickAddBody,
  startForm,
  type DoneStatus,
  type QuickAddState,
  type QuickAddTarget,
} from './quickAddForm.ts';
import { HitImage, WorkSearch } from './WorkSearch.tsx';
import './quick-add.css';

const MEDIA: readonly Medium[] = MEDIUM_CHIPS.flatMap((chip) =>
  chip.enabled && chip.key !== 'all' ? [chip.key] : [],
);

function MediumPicker({ medium, onChange }: { medium: Medium; onChange: (m: Medium) => void }) {
  return (
    <div role="group" aria-label="Medium" className="chips">
      {MEDIUM_CHIPS.filter((chip) => chip.key !== 'all').map((chip) => (
        <button
          key={chip.key}
          type="button"
          className="chip"
          aria-pressed={chip.key === medium}
          disabled={!chip.enabled}
          title={chip.enabled ? undefined : 'Arrives in a later stage'}
          onClick={() => {
            if (chip.key !== 'all') {
              onChange(chip.key);
            }
          }}
        >
          {chip.label}
        </button>
      ))}
    </div>
  );
}

/** The 409 answer: an external ID, or only the title (+ year), matches an entry you have. */
function duplicateEntry(error: Error | null): { entryId: string; byTitle: boolean } | null {
  if (!(error instanceof ApiError) || error.status !== 409) {
    return null;
  }
  const detail = error.detail as { entry_id?: unknown; by_title?: unknown } | undefined;
  return typeof detail?.entry_id === 'string'
    ? { entryId: detail.entry_id, byTitle: detail.by_title === true }
    : null;
}

function TargetSummary({
  medium,
  target,
  form,
  onChange,
}: {
  medium: Medium;
  target: QuickAddTarget;
  form: QuickAddState;
  onChange: (patch: Partial<QuickAddState>) => void;
}) {
  if ('hit' in target) {
    const { hit } = target;
    return (
      <div className="target">
        <HitImage url={hit.cover_url} />
        <span>
          <strong>{hitLabel(hit)}</strong>
          {hit.polish_title && hit.polish_title !== hit.title && (
            <span className="muted"> · {hit.polish_title}</span>
          )}
          <br />
          <span className="muted">from {hit.sources.join(', ')}</span>
        </span>
      </div>
    );
  }
  const extras = MANUAL_EXTRAS[medium];
  return (
    <div className="manual-fields">
      <label>
        Title
        <input
          value={form.title}
          onChange={(event) => {
            onChange({ title: event.target.value });
          }}
        />
      </label>
      <label>
        Polish title
        <input
          value={form.polishTitle}
          onChange={(event) => {
            onChange({ polishTitle: event.target.value });
          }}
        />
      </label>
      <label>
        Year
        <input
          inputMode="numeric"
          value={form.year}
          onChange={(event) => {
            onChange({ year: event.target.value });
          }}
        />
      </label>
      {extras && (
        <>
          <label>
            {extras.creatorLabel}
            <input
              value={form.creator}
              onChange={(event) => {
                onChange({ creator: event.target.value });
              }}
            />
          </label>
          <label>
            {extras.lengthLabel}
            <input
              inputMode="numeric"
              value={form.length}
              onChange={(event) => {
                onChange({ length: event.target.value });
              }}
            />
          </label>
        </>
      )}
      <p className="hint muted">
        Metadata is searched for in the background; unsure matches go to the import review.
      </p>
      {extras && <p className="hint muted">{extras.matchHint}</p>}
    </div>
  );
}

function QuickAddForm({
  medium,
  target,
  initialTitle,
  onBack,
  onAdded,
}: {
  medium: Medium;
  target: QuickAddTarget;
  initialTitle: string;
  onBack: () => void;
  onAdded: (added: QuickAddOut) => void;
}) {
  const [form, setForm] = useState<QuickAddState>(() => startForm(target, initialTitle));
  const add = useQuickAdd();
  const change = (patch: Partial<QuickAddState>) => {
    setForm((before) => ({ ...before, ...patch }));
  };
  const problems = formProblems(form, target);
  const owner = duplicateEntry(add.error);
  const year = new Date().getFullYear();

  return (
    <form
      className="quick-add-form"
      aria-label="Add"
      onSubmit={(event) => {
        event.preventDefault();
        if (problems.length === 0) {
          add.mutate(quickAddBody(medium, target, form), { onSuccess: onAdded });
        }
      }}
    >
      <div className="form-row">
        <TargetSummary medium={medium} target={target} form={form} onChange={change} />
        <button type="button" onClick={onBack}>
          Change
        </button>
      </div>
      <fieldset className="mode">
        <legend>Add as</legend>
        <label>
          <input
            type="radio"
            name="mode"
            checked={form.mode === 'backlog'}
            onChange={() => {
              change({ mode: 'backlog' });
            }}
          />
          Backlog
        </label>
        <label>
          <input
            type="radio"
            name="mode"
            checked={form.mode === 'done'}
            onChange={() => {
              change({ mode: 'done' });
            }}
          />
          Done
        </label>
      </fieldset>
      {form.mode === 'backlog' ? (
        <label>
          Priority
          <select
            value={form.priority === null ? '' : String(form.priority)}
            onChange={(event) => {
              change({ priority: event.target.value ? Number(event.target.value) : null });
            }}
          >
            <option value="">None</option>
            {PRIORITY_VALUES.map((value) => (
              <option key={value} value={value}>
                {value === 1 ? '1 (most wanted)' : String(value)}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <>
          <label>
            Status
            <select
              value={form.status}
              onChange={(event) => {
                change({ status: event.target.value as DoneStatus });
              }}
            >
              {DONE_STATUSES.map((status) => (
                <option key={status} value={status}>
                  {STATUS_LABELS[status]}
                </option>
              ))}
            </select>
          </label>
          <HalfStarInput
            label="Quality"
            value={form.quality}
            onChange={(quality) => {
              change({ quality });
            }}
          />
          <HalfStarInput
            label="Enjoyment"
            value={form.enjoyment}
            onChange={(enjoyment) => {
              change({ enjoyment });
            }}
          />
          <label>
            Thoughts
            <textarea
              rows={3}
              value={form.note}
              onChange={(event) => {
                change({ note: event.target.value });
              }}
            />
          </label>
          <p className="hint muted">Finished today, so it goes into the {year} period.</p>
        </>
      )}
      {problems.map((problem) => (
        <p key={problem} className="error">
          {problem}
        </p>
      ))}
      {add.error && (
        <p role="alert" className="error">
          {add.error.message}{' '}
          {owner && <Link to={`/entries/${owner.entryId}`}>Open the entry you already have</Link>}
          {owner?.byTitle && (
            <button
              type="button"
              disabled={add.isPending}
              onClick={() => {
                add.mutate(
                  { ...quickAddBody(medium, target, form), force: true },
                  {
                    onSuccess: onAdded,
                  },
                );
              }}
            >
              Add anyway
            </button>
          )}
        </p>
      )}
      <div className="form-actions">
        <button type="submit" className="primary" disabled={add.isPending || problems.length > 0}>
          {form.mode === 'backlog' ? 'Add to backlog' : 'Add'}
        </button>
      </div>
    </form>
  );
}

function Added({ added, onAnother }: { added: QuickAddOut; onAnother: () => void }) {
  const { entry } = added;
  const follow = useFollowUp(added.job_id, entry.id);
  let status: string;
  if (!follow.done) {
    status = 'Fetching metadata and the cover in the background…';
  } else if (follow.error !== null) {
    status = `The background fetch failed: ${follow.error}`;
  } else {
    status = coverMessage(follow.job) ?? 'Metadata and cover are done.';
  }
  return (
    <div className="added" role="status">
      <p>
        Added <strong>{entry.work.title}</strong>.{' '}
        <Link to={`/entries/${entry.id}`}>Open the entry</Link>
      </p>
      <p className="muted">{status}</p>
      <button type="button" className="primary" onClick={onAnother}>
        Add another
      </button>
    </div>
  );
}

/**
 * QUICK-ADD (README §11): pick a MEDIUM (the one last worked with), search its SOURCES, then add the hit (or
 * a title typed by hand) to the backlog or as done. Metadata and the cover follow in a job.
 */
export function QuickAddPage() {
  // The MEDIUM last worked with (e.g. the library's Albums table), shared with the library.
  const [medium, setMedium] = useCurrentMedium(MEDIA);
  const [target, setTarget] = useState<QuickAddTarget | null>(null);
  const [manualTitle, setManualTitle] = useState('');
  const [added, setAdded] = useState<QuickAddOut | null>(null);
  const [round, setRound] = useState(0);

  const pick = (hit: SearchHit) => {
    setTarget({ hit });
  };

  return (
    <section className="page quick-add">
      <h1>Quick-add</h1>
      {added ? (
        <Added
          added={added}
          onAnother={() => {
            setAdded(null);
            setTarget(null);
            setRound((n) => n + 1); // a fresh, empty search
          }}
        />
      ) : (
        <>
          <div hidden={target !== null}>
            <MediumPicker medium={medium} onChange={setMedium} />
            <WorkSearch
              key={`${medium}-${String(round)}`}
              medium={medium}
              action={(hit) =>
                hit.entry_id ? null : (
                  <button
                    type="button"
                    className="primary"
                    onClick={() => {
                      pick(hit);
                    }}
                  >
                    Add
                  </button>
                )
              }
              footer={(query) => (
                <p className="not-found">
                  Not found?{' '}
                  <button
                    type="button"
                    onClick={() => {
                      setManualTitle(query);
                      setTarget({ manual: true });
                    }}
                  >
                    Add it by hand
                  </button>
                </p>
              )}
            />
          </div>
          {target && (
            <QuickAddForm
              key={'hit' in target ? `${target.hit.source}:${target.hit.source_id}` : 'manual'}
              medium={medium}
              target={target}
              initialTitle={manualTitle}
              onBack={() => {
                setTarget(null);
              }}
              onAdded={setAdded}
            />
          )}
        </>
      )}
    </section>
  );
}
