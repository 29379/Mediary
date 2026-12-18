import type { Status } from '../../shared/api/client.ts';
import { STATUS_LABELS } from '../library/index.ts';
import type { ScopeDraft } from './scope.ts';
import { toggleStatus } from './scope.ts';
import { usePeriodChoices } from './tierListApi.ts';

const STATUSES = Object.keys(STATUS_LABELS) as Status[];

/** Scope inputs: latest STATUS, a PERIOD played in, a release-year range. */
export function ScopeFields({
  draft,
  onChange,
}: {
  draft: ScopeDraft;
  onChange: (draft: ScopeDraft) => void;
}) {
  const periods = usePeriodChoices();
  const set = (patch: Partial<ScopeDraft>) => {
    onChange({ ...draft, ...patch });
  };
  return (
    <fieldset className="tier-scope">
      <legend>Scope (suggests candidates)</legend>
      <div className="tier-scope-statuses" role="group" aria-label="Statuses">
        {STATUSES.map((status) => (
          <label key={status}>
            <input
              type="checkbox"
              checked={draft.statuses.includes(status)}
              onChange={() => {
                set({ statuses: toggleStatus(draft.statuses, status) });
              }}
            />{' '}
            {STATUS_LABELS[status]}
          </label>
        ))}
      </div>
      <label>
        Period{' '}
        <select
          value={draft.periodId}
          onChange={(e) => {
            set({ periodId: e.target.value });
          }}
        >
          <option value="">Any</option>
          {(periods.data ?? []).map((period) => (
            <option key={period.id} value={period.id}>
              {period.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Released from{' '}
        <input
          inputMode="numeric"
          size={5}
          placeholder="year"
          value={draft.yearFrom}
          onChange={(e) => {
            set({ yearFrom: e.target.value });
          }}
        />
      </label>
      <label>
        to{' '}
        <input
          inputMode="numeric"
          size={5}
          placeholder="year"
          value={draft.yearTo}
          onChange={(e) => {
            set({ yearTo: e.target.value });
          }}
        />
      </label>
    </fieldset>
  );
}
