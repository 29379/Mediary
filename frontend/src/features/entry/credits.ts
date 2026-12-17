// Attribution the SOURCE terms ask for (README §7), shown in the Details tab when the WORK has
// an ID from that source.
export interface SourceCredit {
  readonly source: string;
  readonly text: string;
  readonly url: string;
}

export const SOURCE_CREDITS: readonly SourceCredit[] = [
  { source: 'rawg', text: 'Game data from RAWG', url: 'https://rawg.io' },
  {
    source: 'tmdb',
    text: 'This product uses the TMDB API but is not endorsed or certified by TMDB.',
    url: 'https://www.themoviedb.org',
  },
];

export function creditsFor(sources: readonly string[]): SourceCredit[] {
  return SOURCE_CREDITS.filter((credit) => sources.includes(credit.source));
}
