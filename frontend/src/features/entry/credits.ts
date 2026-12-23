// Attribution the SOURCE terms ask for (README §7), shown in the Details tab when the WORK has
// an ID from that source.
export interface SourceCredit {
  readonly source: string;
  readonly text: string;
  readonly url: string;
}

export const SOURCE_CREDITS: readonly SourceCredit[] = [
  { source: 'rawg', text: 'Game data from RAWG', url: 'https://rawg.io' },
  // One SOURCE name everywhere (adding_a_medium.md F4): the WORK external ID keys.
  ...['tmdb_movie', 'tmdb_tv'].map((source) => ({
    source,
    text: 'This product uses the TMDB API but is not endorsed or certified by TMDB.',
    url: 'https://www.themoviedb.org',
  })),
  // TVmaze's API data is CC BY-SA, which asks for a credit with a link.
  { source: 'tvmaze', text: 'TV data from TVmaze (CC BY-SA)', url: 'https://www.tvmaze.com' },
];

/** Every distinct credit, for the Settings page's Credits section. */
export function allCredits(): SourceCredit[] {
  const seen = new Set<string>();
  return SOURCE_CREDITS.filter(
    (credit) => !seen.has(credit.text) && Boolean(seen.add(credit.text)),
  );
}

export function creditsFor(sources: readonly string[]): SourceCredit[] {
  return SOURCE_CREDITS.filter((credit) => sources.includes(credit.source));
}
