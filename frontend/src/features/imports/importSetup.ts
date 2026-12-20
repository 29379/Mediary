// The Import page's importers, their default paths and the remembered paths (README §7).
// Paths are on the PC running the server; relative ones resolve from `backend/`, where it runs.

export type SavedSite = 'glitchwave' | 'metacritic' | 'hltb';

/** Importers that read a file or folder from a path. */
export type PathImporter = 'spreadsheet' | SavedSite;

export const SAVED_SITES: readonly { key: SavedSite; label: string }[] = [
  { key: 'glitchwave', label: 'Glitchwave' },
  { key: 'metacritic', label: 'Metacritic' },
  { key: 'hltb', label: 'HowLongToBeat' },
];

/** README §4's default locations. */
export const DEFAULT_PATHS: Readonly<Record<PathImporter, string>> = {
  spreadsheet: '../local_files/Gaming backlog.xlsx',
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
