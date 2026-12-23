import type { Medium, PeriodMode } from '../../shared/api/client.ts';
import { MODES } from './periodChoices.ts';
import { ALL_LABELS, modeLabel, type PeriodChoice } from './scope.ts';

/** The played / release toggle and the PERIOD / year picker; one per dashboard (stage 39). */
export function PeriodControls({
  medium,
  mode,
  period,
  choices,
  onMode,
  onPeriod,
}: {
  /** The MEDIUM whose verb labels the toggle ("Period watched"). */
  medium: Medium;
  mode: PeriodMode;
  period: string | null;
  choices: readonly PeriodChoice[];
  onMode: (mode: PeriodMode) => void;
  onPeriod: (period: string | null) => void;
}) {
  return (
    <>
      <div role="radiogroup" aria-label="Count by" className="dash-toggle">
        {MODES.map((m) => (
          <button
            key={m}
            type="button"
            role="radio"
            aria-checked={mode === m}
            className={mode === m ? 'active' : undefined}
            onClick={() => {
              onMode(m);
            }}
          >
            {modeLabel(m, medium)}
          </button>
        ))}
      </div>
      <label>
        <select
          aria-label={mode === 'played' ? 'Period' : 'Release year'}
          value={period ?? ''}
          onChange={(event) => {
            onPeriod(event.target.value || null);
          }}
        >
          <option value="">{ALL_LABELS[mode]}</option>
          {choices.map((choice) => (
            <option key={choice.value} value={choice.value}>
              {choice.label}
            </option>
          ))}
        </select>
      </label>
    </>
  );
}
