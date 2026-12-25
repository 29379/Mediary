import { useState } from 'react';

import type { Medium, Preferences } from '../../shared/api/client.ts';
import { ENABLED_MEDIA, PLAYED_VERB, mediumLabel } from '../library/index.ts';
import { capExample, ruleError } from './hofCaps.ts';

type HofCaps = Preferences['hof_caps'][Medium];
type Field = keyof NonNullable<HofCaps>;

const FIELDS: readonly { key: Field; label: string }[] = [
  { key: 'all_time', label: '🏆 cap' },
  { key: 'period_step', label: '❤️ step' },
  { key: 'period_min', label: '❤️ min' },
  { key: 'period_max', label: '❤️ max' },
];

/** The example under each row: how many ❤️ slots a PERIOD with this many played gets. */
export const EXAMPLE_PLAYED = 16;

type Draft = Partial<Record<Medium, Record<Field, string>>>;

function toDraft(caps: Preferences['hof_caps']): Draft {
  const draft: Draft = {};
  for (const medium of ENABLED_MEDIA) {
    const found = caps[medium];
    if (found) {
      draft[medium] = {
        all_time: String(found.all_time),
        period_step: String(found.period_step),
        period_min: String(found.period_min),
        period_max: String(found.period_max),
      };
    }
  }
  return draft;
}

function parseRow(row: Record<Field, string>) {
  return {
    all_time: Number(row.all_time),
    period_step: Number(row.period_step),
    period_min: Number(row.period_min),
    period_max: Number(row.period_max),
  };
}

/** Settings → HoF caps (stage 45, ADR-0020): per MEDIUM, the fixed 🏆 cap and the ❤️ rule
 * clamp(ceil(played / step), min, max), with a live example. Saves the whole settings. */
export function HofCapsForm({
  settings,
  pending,
  onSave,
}: {
  settings: Preferences;
  pending: boolean;
  onSave: (body: Preferences) => void;
}) {
  const [draft, setDraft] = useState<Draft>(() => toDraft(settings.hof_caps));
  const [error, setError] = useState<string | null>(null);
  const media = ENABLED_MEDIA.filter((medium) => draft[medium] !== undefined);
  const set = (medium: Medium, field: Field, value: string) => {
    setDraft((old) => {
      const row = old[medium];
      return row ? { ...old, [medium]: { ...row, [field]: value } } : old;
    });
  };
  const save = () => {
    const caps: Preferences['hof_caps'] = { ...settings.hof_caps };
    for (const medium of media) {
      const row = draft[medium];
      if (!row) {
        continue;
      }
      const parsed = parseRow(row);
      const problem = ruleError(parsed);
      if (problem) {
        setError(`${mediumLabel(medium)}: ${problem}`);
        return;
      }
      caps[medium] = parsed;
    }
    setError(null);
    onSave({ ...settings, hof_caps: caps });
  };
  return (
    <section aria-labelledby="settings-hof-caps" className="hof-caps">
      <h2 id="settings-hof-caps">Hall of fame caps</h2>
      <p className="muted hint">
        The 🏆 all-time list has a fixed cap. A period's ❤️ cap grows with how many entries were
        played in it: played ÷ step, rounded up, kept between min and max.
      </p>
      <table className="hof-caps-table">
        <thead>
          <tr>
            <th scope="col">Medium</th>
            {FIELDS.map((field) => (
              <th key={field.key} scope="col">
                {field.label}
              </th>
            ))}
            <th scope="col">Example</th>
          </tr>
        </thead>
        <tbody>
          {media.map((medium) => {
            const row = draft[medium];
            if (!row) {
              return null;
            }
            const parsed = parseRow(row);
            const valid = ruleError(parsed) === null;
            return (
              <tr key={medium}>
                <th scope="row">{mediumLabel(medium)}</th>
                {FIELDS.map((field) => (
                  <td key={field.key}>
                    <input
                      type="number"
                      min={1}
                      step={1}
                      value={row[field.key]}
                      aria-label={`${mediumLabel(medium)} ${field.label}`}
                      onChange={(event) => {
                        set(medium, field.key, event.target.value);
                      }}
                    />
                  </td>
                ))}
                <td className="muted">
                  {valid ? capExample(EXAMPLE_PLAYED, parsed, PLAYED_VERB[medium]) : '—'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <div className="form-actions">
        <button type="button" className="primary" disabled={pending} onClick={save}>
          Save caps
        </button>
      </div>
    </section>
  );
}
