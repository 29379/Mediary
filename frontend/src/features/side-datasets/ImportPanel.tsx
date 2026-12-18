import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { apiRequest } from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import { NONE } from '../library/index.ts';
import { parseImportResult, type ImportResult } from './importResult.ts';
import { SIDE_KEY } from './sideApi.ts';

const PATH_KEY = 'mediary.sideDatasets.importPath';

function readPath(): string {
  try {
    return window.localStorage.getItem(PATH_KEY) ?? '';
  } catch {
    return '';
  }
}

function show(value: string | number | null): string {
  return value === null || value === '' ? NONE : String(value);
}

function ChangesForm({ result }: { result: ImportResult }) {
  const client = useQueryClient();
  const [kept, setKept] = useState<ReadonlySet<number>>(
    () => new Set(result.changes.map((_c, i) => i)),
  );
  const apply = useMutation({
    mutationFn: () =>
      apiRequest('post', '/api/side-datasets/{dataset_id}/import-changes', {
        params: { dataset_id: result.datasetId ?? '' },
        body: { changes: result.changes.filter((_c, i) => kept.has(i)) },
      }),
    onSettled: () => client.invalidateQueries({ queryKey: [SIDE_KEY] }),
  });
  const toggle = (i: number) => {
    setKept((current) => {
      const next = new Set(current);
      if (next.has(i)) {
        next.delete(i);
      } else {
        next.add(i);
      }
      return next;
    });
  };
  if (apply.data) {
    return <p role="status">Applied {apply.data.applied} changes.</p>;
  }
  return (
    <form
      aria-label="Changes to confirm"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        apply.mutate();
      }}
    >
      <p>
        The file differs from the app in {result.changes.length} places. Tick the ones to take from
        the file; the rest keep the app's value.
      </p>
      <table className="side-table">
        <thead>
          <tr>
            <th scope="col">Take</th>
            <th scope="col">Subject</th>
            <th scope="col">Item</th>
            <th scope="col">Field</th>
            <th scope="col">In the app</th>
            <th scope="col">In the file</th>
          </tr>
        </thead>
        <tbody>
          {result.changes.map((change, i) => (
            <tr key={`${change.item_id}-${change.field}`}>
              <td>
                <input
                  type="checkbox"
                  aria-label={`Take ${change.field} of ${change.item}`}
                  checked={kept.has(i)}
                  onChange={() => {
                    toggle(i);
                  }}
                />
              </td>
              <td>{change.subject}</td>
              <td>{change.item}</td>
              <td>{change.field}</td>
              <td>{show(change.old)}</td>
              <td>{show(change.new)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {apply.error && (
        <p role="alert" className="error">
          {apply.error.message}
        </p>
      )}
      <button type="submit" disabled={apply.isPending || kept.size === 0}>
        Apply {kept.size} changes
      </button>
    </form>
  );
}

/** Import or re-import the boss sheet (a job); a re-import's differences need confirming. */
export function ImportPanel({ datasetId }: { datasetId: string | null }) {
  const client = useQueryClient();
  const [path, setPath] = useState(readPath);
  const [dryRun, setDryRun] = useState(false);
  const task = useJobTask(() => client.invalidateQueries({ queryKey: [SIDE_KEY] }));
  const result = task.result ? parseImportResult(task.result.result) : null;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    try {
      window.localStorage.setItem(PATH_KEY, path);
    } catch {
      // Storage unavailable: the path is only kept for this visit.
    }
    task.run(() =>
      apiRequest('post', '/api/imports/side-dataset', {
        body: { path: path.trim(), dry_run: dryRun },
      }),
    );
  };
  return (
    <section className="side-section" aria-label={datasetId ? 'Re-import' : 'Import'}>
      <h2>{datasetId ? 'Re-import from the spreadsheet' : 'Import the boss sheet'}</h2>
      <p className="muted side-footnote">
        A path on the PC running Mediary (the workbook with “FS Bosses - Database”, or a CSV). New
        items are appended; changed categories, ratings or images are listed for you to confirm. The
        order in the app never changes.
      </p>
      <form className="side-import-form" onSubmit={submit}>
        <label>
          File{' '}
          <input
            required
            value={path}
            size={48}
            placeholder="C:\…\Gaming backlog.xlsx"
            onChange={(e) => {
              setPath(e.target.value);
            }}
          />
        </label>
        <label>
          <input
            type="checkbox"
            checked={dryRun}
            onChange={(e) => {
              setDryRun(e.target.checked);
            }}
          />{' '}
          Preview only
        </label>
        <button type="submit" disabled={task.running}>
          {task.running ? 'Importing…' : 'Import'}
        </button>
      </form>
      {task.error && (
        <p role="alert" className="error">
          The import failed: {task.error.message}
        </p>
      )}
      {result && (
        <div className="side-import-result" role="status">
          <p>
            {result.report.dry_run ? 'Preview: ' : ''}
            {result.firstImport ? 'First import. ' : ''}read {result.report.read}, created{' '}
            {result.report.created}, unchanged {result.report.skipped}.
          </p>
          {result.report.warnings.length > 0 && (
            <ul className="side-warnings">
              {result.report.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}
          {result.changes.length === 0 && <p>No differences to confirm.</p>}
        </div>
      )}
      {result && result.changes.length > 0 && !result.report.dry_run && (
        <ChangesForm result={result} />
      )}
      {result && result.changes.length > 0 && result.report.dry_run && (
        <p className="muted">
          {result.changes.length} differences found; run without “Preview only” to confirm them.
        </p>
      )}
    </section>
  );
}
