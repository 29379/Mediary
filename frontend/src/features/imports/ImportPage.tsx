import { useState, type FormEvent, type ReactNode } from 'react';
import { Link } from 'react-router';

import { useReviewItems } from '../import-review/index.ts';
import { useImportRun, type ImportRequest } from './importApi.ts';
import { parseImportReport, totalsLine, type ImportReport } from './importReport.ts';
import {
  CSV_SCALES,
  rememberCsvChoice,
  rememberPath,
  SAVED_SITES,
  storedCsvChoice,
  storedPath,
  type CsvScale,
  type SavedSite,
} from './importSetup.ts';
import './imports.css';

function Report({ report }: { report: ImportReport }) {
  return (
    <div className="import-report" role="status">
      <p>
        <strong>{report.dryRun ? 'Dry run, nothing was saved: ' : 'Done: '}</strong>
        {totalsLine(report)}.
      </p>
      {report.counts.length > 0 && (
        <p className="muted">
          {report.counts.map(([name, count]) => `${name} ${String(count)}`).join(' · ')}
        </p>
      )}
      {report.overCap.length > 0 && (
        <p>
          Over cap:{' '}
          {report.overCap
            .map((list) => `${list.list_name} (${String(list.count)} / ${String(list.cap)})`)
            .join(', ')}
        </p>
      )}
      {report.warnings.length > 0 && (
        <details>
          <summary>{report.warnings.length} warnings</summary>
          <ul>
            {report.warnings.map((warning, i) => (
              <li key={i}>{warning}</li>
            ))}
          </ul>
        </details>
      )}
      {report.unmatched.length > 0 && (
        <details>
          <summary>{report.unmatched.length} unmatched rows</summary>
          <ul>
            {report.unmatched.map((row, i) => (
              <li key={i}>
                {row.row}: {row.title} ({row.reason})
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** One importer: its fields, a dry-run box and Run; then the job's progress and its report. */
function ImportCard({
  title,
  label,
  children,
  request,
  onRun,
  initialDryRun = false,
}: {
  title: string;
  /** Accessible name of the form ("Spreadsheet import", …). */
  label: string;
  children?: ReactNode;
  request: (dryRun: boolean) => ImportRequest;
  onRun?: () => void;
  /** Start with the dry run ticked (the generic CSV: read the report before importing). */
  initialDryRun?: boolean;
}) {
  const run = useImportRun();
  const [dryRun, setDryRun] = useState(initialDryRun);
  const report = run.result ? parseImportReport(run.result.result) : null;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onRun?.();
    run.start(request(dryRun));
  };
  return (
    <section className="import-card">
      <h2>{title}</h2>
      <form aria-label={label} onSubmit={submit}>
        {children}
        <label>
          <input
            type="checkbox"
            checked={dryRun}
            onChange={(event) => {
              setDryRun(event.target.checked);
            }}
          />{' '}
          Dry run (show what would change, save nothing)
        </label>
        <div className="form-actions">
          <button type="submit" className="primary" disabled={run.running}>
            {run.running ? 'Importing…' : dryRun ? 'Run dry run' : 'Import'}
          </button>
          {run.running && (
            <span className="muted" role="status">
              Running… {run.job?.message ?? ''}
            </span>
          )}
        </div>
      </form>
      {run.error && (
        <p role="alert" className="error">
          The import failed: {run.error.message}
        </p>
      )}
      {report && !run.running && <Report report={report} />}
    </section>
  );
}

function PathField({
  value,
  onChange,
  label,
}: {
  value: string;
  onChange: (value: string) => void;
  label: string;
}) {
  return (
    <label className="import-path">
      {label}{' '}
      <input
        required
        value={value}
        size={48}
        onChange={(event) => {
          onChange(event.target.value);
        }}
      />
    </label>
  );
}

function SpreadsheetCard() {
  const [path, setPath] = useState(() => storedPath('spreadsheet'));
  const [covers, setCovers] = useState(false);
  return (
    <ImportCard
      title="Spreadsheet"
      label="Spreadsheet import"
      onRun={() => {
        rememberPath('spreadsheet', path.trim());
      }}
      request={(dryRun) => ({ kind: 'spreadsheet', path: path.trim(), dryRun, covers })}
    >
      <p className="muted">
        The Google Sheets tracker as an .xlsx file. Safe to re-run: rows already imported are
        updated, not duplicated.
      </p>
      <PathField label="File" value={path} onChange={setPath} />
      <label>
        <input
          type="checkbox"
          checked={covers}
          onChange={(event) => {
            setCovers(event.target.checked);
          }}
        />{' '}
        Also import each row's picture as its cover
      </label>
    </ImportCard>
  );
}

/** The SHOPPING LIST from the same workbook's "shoping spree" sheet (stage 32). */
function ShoppingCard() {
  const [path, setPath] = useState(() => storedPath('spreadsheet'));
  return (
    <ImportCard
      title="Shopping list"
      label="Shopping list import"
      onRun={() => {
        rememberPath('spreadsheet', path.trim());
      }}
      request={(dryRun) => ({ kind: 'shopping', path: path.trim(), dryRun })}
    >
      <p className="muted">
        The tracker's &quot;shoping spree&quot; sheet: shops with budgets, items and their price
        offers (the counts are offers). Safe to re-run. Items are linked to wanted hardware or to
        the game of the same title; see them on the <Link to="/shopping">Shopping list</Link>.
      </p>
      <PathField label="File" value={path} onChange={setPath} />
    </ImportCard>
  );
}

function SteamCard() {
  return (
    <ImportCard
      title="Steam owned games"
      label="Steam import"
      request={(dryRun) => ({ kind: 'steam', dryRun })}
    >
      <p className="muted">
        Owned games and playtime from the Steam Web API. Needs <code>[keys] steam</code> and{' '}
        <code>[accounts] steam_id</code> in <code>data/config.local.toml</code> and public game
        details on the profile. Unknown games become Backlog entries, flagged in Import review.
      </p>
    </ImportCard>
  );
}

function SavedPagesCard() {
  const [site, setSite] = useState<SavedSite>('glitchwave');
  const [path, setPath] = useState(() => storedPath('glitchwave'));
  const pickSite = (next: SavedSite) => {
    setSite(next);
    setPath(storedPath(next));
  };
  return (
    <ImportCard
      title="Saved pages"
      label="Saved pages import"
      onRun={() => {
        rememberPath(site, path.trim());
      }}
      request={(dryRun) => ({ kind: 'saved-pages', site, path: path.trim(), dryRun })}
    >
      <p className="muted">
        Your own rating pages saved from the site as .html files (one file or a folder). Mediary
        never contacts these sites. Unsure matches and rating conflicts go to Import review.
      </p>
      <label>
        Site{' '}
        <select
          value={site}
          onChange={(event) => {
            pickSite(event.target.value as SavedSite);
          }}
        >
          {SAVED_SITES.map(({ key, label }) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <PathField label="File or folder" value={path} onChange={setPath} />
    </ImportCard>
  );
}

/** Any MEDIUM from a CSV in the generic template (stage 37, `docs/generic_csv.md`). */
function GenericCsvCard() {
  const [path, setPath] = useState(() => storedPath('csv'));
  const [choice, setChoice] = useState(storedCsvChoice);
  return (
    <ImportCard
      title="Generic CSV"
      label="Generic CSV import"
      initialDryRun
      onRun={() => {
        rememberPath('csv', path.trim());
        rememberCsvChoice(choice.fileId.trim(), choice.scale);
      }}
      request={(dryRun) => ({
        kind: 'csv',
        path: path.trim(),
        fileId: choice.fileId.trim(),
        scale: choice.scale,
        dryRun,
      })}
    >
      <p className="muted">
        Any medium from a site without its own importer, in the template described in{' '}
        <code>docs/generic_csv.md</code> (an example is next to it). Rows with a mistake are listed
        by row number and skipped. Run the dry run first and read the report.
      </p>
      <PathField label="File" value={path} onChange={setPath} />
      <label className="import-path">
        File id{' '}
        <input
          required
          title="Letters, digits, _ . - (re-runs of the same file must use the same id)"
          placeholder="e.g. goodreads"
          value={choice.fileId}
          onChange={(event) => {
            setChoice({ ...choice, fileId: event.target.value });
          }}
        />
      </label>
      <label>
        Rating scale{' '}
        <select
          value={choice.scale}
          onChange={(event) => {
            setChoice({ ...choice, scale: event.target.value as CsvScale });
          }}
        >
          {CSV_SCALES.map((scale) => (
            <option key={scale} value={scale}>
              {scale}
            </option>
          ))}
        </select>
      </label>
    </ImportCard>
  );
}

function ReviewLink() {
  const items = useReviewItems();
  const open = items.data?.length;
  return (
    <p>
      <Link to="/import/review">
        Import review{open === undefined ? '' : ` (${String(open)} to review)`}
      </Link>{' '}
      <span className="muted">· matches and conflicts the importers could not settle.</span>
    </p>
  );
}

/**
 * `/import`: run the IMPORTERS (README §7) from the UI. Paths are on the PC running the server;
 * relative paths start from `backend/`. The boss SIDE DATASET is imported on its own page.
 */
export function ImportPage() {
  return (
    <section className="page imports-page">
      <h1>Import</h1>
      <ReviewLink />
      <p className="muted">
        Paths are on the PC running Mediary; relative ones start from the <code>backend</code>{' '}
        folder. The boss data is imported from <Link to="/side-datasets">Side datasets</Link>.
      </p>
      <SpreadsheetCard />
      <ShoppingCard />
      <SteamCard />
      <SavedPagesCard />
      <GenericCsvCard />
    </section>
  );
}
