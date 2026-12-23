import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import { LIBRARY, makeItem, openAllGroups } from './__fixtures__/library.ts';
import { columnLabel, compactFields, defaultColumnIds } from './columns.ts';
import { NONE, formatLength, formatProgress } from './format.ts';
import { COVER_RATIO, ENABLED_MEDIA, enabledMedium } from './media.ts';
import { LibraryView } from './LibraryView.tsx';

const HARBOUR = makeItem({
  medium: 'tv',
  title: 'Harbour Lights',
  status: 'in_progress',
  length: 1080,
  creators: ['Anna Nowak'],
  sections: 2,
  parts: 24,
  progress: 12,
});

const SHOWS = {
  ...LIBRARY,
  medium: 'tv' as const,
  total: 1,
  groups: [{ key: 'in_progress', label: 'In progress', count: 1, items: [HARBOUR] }],
};

describe('TV columns (stage 38)', () => {
  it('enables the TV chip with 2:3 covers; every MEDIUM chip is on', () => {
    expect(ENABLED_MEDIA).toEqual(['game', 'book', 'film', 'tv', 'album']);
    expect(enabledMedium('tv')).toBe('tv');
    expect(COVER_RATIO.tv).toBe('2 / 3');
  });

  it('gives TV seasons, episodes and progress; others keep theirs', () => {
    expect(defaultColumnIds('tv')).toEqual(
      expect.arrayContaining(['creator', 'sections', 'parts', 'progress', 'length']),
    );
    expect(columnLabel('sections', 'tv')).toBe('Seasons');
    expect(columnLabel('parts', 'tv')).toBe('Episodes');
    expect(columnLabel('parts', 'album')).toBe('Tracks');
    expect(defaultColumnIds('film')).not.toContain('progress');
    expect(defaultColumnIds('album')).not.toContain('sections');
    expect(compactFields('tv')).toEqual(['status', 'progress', 'enjoyment']);
    expect(formatLength(HARBOUR)).toBe('1080 min');
  });

  it('shows progress in episodes out of the show, and other media in their unit', () => {
    expect(formatProgress(HARBOUR)).toBe('12 / 24 episodes');
    expect(formatProgress({ ...HARBOUR, parts: null })).toBe('12 episodes');
    expect(formatProgress({ ...HARBOUR, progress: null })).toBe(NONE);
    expect(formatProgress(makeItem({ medium: 'game', progress: 3.5 }))).toBe('3.5 h');
  });

  it('renders the TV table with Seasons, Episodes and Progress', () => {
    stubViewport(1280);
    openAllGroups(SHOWS);
    render(
      <MemoryRouter>
        <LibraryView library={SHOWS} medium="tv" layout="table" />
      </MemoryRouter>,
    );
    const headers = screen.getAllByRole('columnheader').map((th) => th.textContent);
    expect(headers).toEqual(expect.arrayContaining(['Seasons', 'Episodes', 'Progress']));
    expect(screen.getByText('12 / 24 episodes')).toBeInTheDocument();
  });
});
