// A finished import job's ImportReport (`mediary.imports.report`), read defensively: job results
// are untyped in the OpenAPI schema.

export interface UnmatchedRow {
  readonly row: string;
  readonly title: string;
  readonly reason: string;
}

export interface OverCapList {
  readonly list_name: string;
  readonly count: number;
  readonly cap: number;
}

export interface ImportReport {
  readonly importer: string;
  readonly dryRun: boolean;
  readonly read: number;
  readonly created: number;
  readonly updated: number;
  readonly skipped: number;
  readonly counts: readonly (readonly [string, number])[];
  readonly warnings: readonly string[];
  readonly overCap: readonly OverCapList[];
  readonly unmatched: readonly UnmatchedRow[];
}

function num(value: unknown): number {
  return typeof value === 'number' ? value : 0;
}

function list<T>(value: unknown, keep: (item: Record<string, unknown>) => T | null): T[] {
  if (!Array.isArray(value)) {
    return [];
  }
  return value.flatMap((item: unknown) => {
    if (typeof item !== 'object' || item === null) {
      return [];
    }
    const kept = keep(item as Record<string, unknown>);
    return kept === null ? [] : [kept];
  });
}

const str = (value: unknown): string => (typeof value === 'string' ? value : '');

export function parseImportReport(result: unknown): ImportReport | null {
  if (typeof result !== 'object' || result === null) {
    return null;
  }
  const raw = result as Record<string, unknown>;
  if (typeof raw.importer !== 'string') {
    return null;
  }
  const counts =
    typeof raw.counts === 'object' && raw.counts !== null
      ? Object.entries(raw.counts as Record<string, unknown>).flatMap(([name, value]) =>
          typeof value === 'number' ? [[name, value] as const] : [],
        )
      : [];
  return {
    importer: raw.importer,
    dryRun: raw.dry_run === true,
    read: num(raw.read),
    created: num(raw.created),
    updated: num(raw.updated),
    skipped: num(raw.skipped),
    counts,
    warnings: Array.isArray(raw.warnings)
      ? raw.warnings.filter((w): w is string => typeof w === 'string')
      : [],
    overCap: list(raw.over_cap, (item) =>
      typeof item.list_name === 'string'
        ? { list_name: item.list_name, count: num(item.count), cap: num(item.cap) }
        : null,
    ),
    unmatched: list(raw.unmatched, (item) => ({
      row: str(item.row),
      title: str(item.title),
      reason: str(item.reason),
    })),
  };
}

/** "read 12, created 3, updated 4, skipped 5". */
export function totalsLine(report: ImportReport): string {
  return `read ${String(report.read)}, created ${String(report.created)}, updated ${String(
    report.updated,
  )}, skipped ${String(report.skipped)}`;
}
