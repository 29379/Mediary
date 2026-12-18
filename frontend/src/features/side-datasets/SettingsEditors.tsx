import { useState, type FormEvent } from 'react';

import {
  apiRequest,
  type DatasetParameters,
  type SideDataset,
  type SideDictionaryEntry,
} from '../../shared/api/client.ts';
import { moveItem } from './itemOrder.ts';
import type { useSideEdit } from './sideApi.ts';

type Edit = ReturnType<typeof useSideEdit>;

/** The DICTIONARY in order: the first group is Main, the first source the base game. */
export function DictionaryEditor({ dataset, edit }: { dataset: SideDataset; edit: Edit }) {
  return <DictionaryForm key={JSON.stringify(dataset.dictionary)} dataset={dataset} edit={edit} />;
}

function DictionaryForm({ dataset, edit }: { dataset: SideDataset; edit: Edit }) {
  const [rows, setRows] = useState<SideDictionaryEntry[]>(() => [...dataset.dictionary]);
  const update = (index: number, patch: Partial<SideDictionaryEntry>) => {
    setRows((current) => current.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    edit.mutate(() =>
      apiRequest('put', '/api/side-datasets/{dataset_id}/dictionary', {
        params: { dataset_id: dataset.id },
        body: rows.map((row) => ({
          category: row.category.trim(),
          group: row.group.trim(),
          source: row.source.trim(),
        })),
      }),
    );
  };
  return (
    <section className="side-section" aria-label="Dictionary">
      <h2>Dictionary</h2>
      <p className="muted side-footnote">
        Category → group and source. Order matters: the first group listed is the main one, the
        first source the base game.
      </p>
      <form onSubmit={submit}>
        <table className="side-table side-dictionary">
          <thead>
            <tr>
              <th scope="col">Category</th>
              <th scope="col">Group</th>
              <th scope="col">Source</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i}>
                {(['category', 'group', 'source'] as const).map((field) => (
                  <td key={field}>
                    <input
                      required
                      aria-label={`Row ${String(i + 1)} ${field}`}
                      value={row[field]}
                      onChange={(e) => {
                        update(i, { [field]: e.target.value });
                      }}
                    />
                  </td>
                ))}
                <td className="side-row-actions">
                  <button
                    type="button"
                    aria-label={`Move row ${String(i + 1)} up`}
                    disabled={i === 0}
                    onClick={() => {
                      setRows((current) => moveItem(current, i, i - 1));
                    }}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    aria-label={`Remove row ${String(i + 1)}`}
                    onClick={() => {
                      setRows((current) => current.filter((_row, j) => j !== i));
                    }}
                  >
                    ✕
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="side-form-actions">
          <button
            type="button"
            onClick={() => {
              setRows((current) => [
                ...current,
                {
                  category: '',
                  group: current.at(-1)?.group ?? '',
                  source: current.at(-1)?.source ?? '',
                },
              ]);
            }}
          >
            Add row
          </button>
          <button type="submit" disabled={edit.isPending}>
            Save dictionary
          </button>
        </div>
      </form>
    </section>
  );
}

const PARAMETER_FIELDS: readonly {
  key: keyof DatasetParameters;
  label: string;
  step: number;
  min: number;
}[] = [
  { key: 'min_valid_rating', label: 'Lowest valid rating', step: 1, min: 0 },
  { key: 'small_sample_n', label: 'Small sample below n', step: 1, min: 1 },
  { key: 'window_half_width', label: 'Progression window (± share)', step: 0.01, min: 0 },
  { key: 'min_items_per_window', label: 'Minimum items per window', step: 1, min: 1 },
  { key: 'moving_average_half_window', label: 'Moving average (± items)', step: 1, min: 0 },
];

export function ParametersEditor({ dataset, edit }: { dataset: SideDataset; edit: Edit }) {
  return <ParametersForm key={JSON.stringify(dataset.parameters)} dataset={dataset} edit={edit} />;
}

function ParametersForm({ dataset, edit }: { dataset: SideDataset; edit: Edit }) {
  const [values, setValues] = useState<Record<keyof DatasetParameters, string>>(() => {
    const p = dataset.parameters;
    return {
      min_valid_rating: String(p.min_valid_rating),
      small_sample_n: String(p.small_sample_n),
      window_half_width: String(p.window_half_width),
      min_items_per_window: String(p.min_items_per_window),
      moving_average_half_window: String(p.moving_average_half_window),
    };
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    edit.mutate(() =>
      apiRequest('put', '/api/side-datasets/{dataset_id}/parameters', {
        params: { dataset_id: dataset.id },
        body: {
          min_valid_rating: Number(values.min_valid_rating),
          small_sample_n: Number(values.small_sample_n),
          window_half_width: Number(values.window_half_width),
          min_items_per_window: Number(values.min_items_per_window),
          moving_average_half_window: Number(values.moving_average_half_window),
        },
      }),
    );
  };
  return (
    <section className="side-section" aria-label="Parameters">
      <h2>Parameters</h2>
      <form className="side-parameters" onSubmit={submit}>
        {PARAMETER_FIELDS.map((field) => (
          <label key={field.key}>
            {field.label}{' '}
            <input
              type="number"
              required
              min={field.min}
              step={field.step}
              value={values[field.key]}
              onChange={(e) => {
                setValues((current) => ({ ...current, [field.key]: e.target.value }));
              }}
            />
          </label>
        ))}
        <button type="submit" disabled={edit.isPending}>
          Save parameters
        </button>
      </form>
    </section>
  );
}
