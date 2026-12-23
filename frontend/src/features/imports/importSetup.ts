// The Import page's importers, their default paths and the remembered paths (README §7).
// Paths are on the PC running the server; relative ones resolve from `backend/`, where it runs.

export type SavedSite = 'glitchwave' | 'metacritic' | 'hltb';

/** Importers that read a file or folder from a path. */
export type PathImporter = 'spreadsheet' | 'csv' | SavedSite;

export const SAVED_SITES: readonly { key: SavedSite; label: string }[] = [
  { key: 'glitchwave', label: 'Glitchwave' },
  { key: 'metacritic', label: 'Metacritic' },
  { key: 'hltb', label: 'HowLongToBeat' },
];

/** README §4's default locations. */
export const DEFAULT_PATHS: Readonly<Record<PathImporter, string>> = {
  spreadsheet: '../local_files/Gaming backlog.xlsx',
  csv: '../local_files/exports/generic.csv',
  glitchwave: '../local_files/exports/glitchwave',
  metacritic: '../local_files/exports/metacritic',
  hltb: '../local_files/exports/hltb',
};

export function pathKey(importer: PathImporter): string {
  return `mediary.imports.path.${importer}`;
}

/** The last path used for `importer`, else its default. */
export function storedPath(importer: PathImporter): string {
  try {
    return window.localStorage.getItem(pathKey(importer)) ?? DEFAULT_PATHS[importer];
  } catch {
    return DEFAULT_PATHS[importer];
  }
}

export function rememberPath(importer: PathImporter, path: string): void {
  try {
    window.localStorage.setItem(pathKey(importer), path);
  } catch {
    // Storage unavailable (private mode): the path is only kept for this visit.
  }
}

/** The generic CSV's rating scales (`generic_csv.toml` `scales`; the first is the default). */
export const CSV_SCALES = ['0.5-5', '1-5', '1-10', '1-100'] as const;
export type CsvScale = (typeof CSV_SCALES)[number];

const FILE_ID_KEY = 'mediary.imports.csv.fileId';
const SCALE_KEY = 'mediary.imports.csv.scale';

/** The last file id and scale used for a generic CSV (the file id keys its rows on re-runs). */
export function storedCsvChoice(): { fileId: string; scale: CsvScale } {
  try {
    const scale = window.localStorage.getItem(SCALE_KEY);
    return {
      fileId: window.localStorage.getItem(FILE_ID_KEY) ?? '',
      scale: CSV_SCALES.find((known) => known === scale) ?? CSV_SCALES[0],
    };
  } catch {
    return { fileId: '', scale: CSV_SCALES[0] };
  }
}

export function rememberCsvChoice(fileId: string, scale: CsvScale): void {
  try {
    window.localStorage.setItem(FILE_ID_KEY, fileId);
    window.localStorage.setItem(SCALE_KEY, scale);
  } catch {
    // Storage unavailable: kept for this visit only.
  }
}
