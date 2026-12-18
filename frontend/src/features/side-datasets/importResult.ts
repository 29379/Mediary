// The boss import job's result, read defensively (job results are untyped JSON).
import type { SideItemChange } from '../../shared/api/client.ts';

export interface ImportResult {
  readonly report: {
    readonly dry_run: boolean;
    readonly read: number;
    readonly created: number;
    readonly updated: number;
    readonly skipped: number;
    readonly warnings: readonly string[];
  };
  readonly datasetId: string | null;
  readonly firstImport: boolean;
  readonly changes: readonly SideItemChange[];
}

/** The import job's result (`{report, dataset_id, first_import, changes}`), defensively read. */
export function parseImportResult(result: unknown): ImportResult | null {
  if (typeof result !== 'object' || result === null) {
    return null;
  }
  const raw = result as Record<string, unknown>;
  const report = (raw.report ?? {}) as Record<string, unknown>;
  const num = (value: unknown) => (typeof value === 'number' ? value : 0);
  return {
    report: {
      dry_run: report.dry_run === true,
      read: num(report.read),
      created: num(report.created),
      updated: num(report.updated),
      skipped: num(report.skipped),
      warnings: Array.isArray(report.warnings) ? (report.warnings as string[]) : [],
    },
    datasetId: typeof raw.dataset_id === 'string' ? raw.dataset_id : null,
    firstImport: raw.first_import === true,
    changes: Array.isArray(raw.changes) ? (raw.changes as SideItemChange[]) : [],
  };
}
