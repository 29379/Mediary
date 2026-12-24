import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import { LIBRARY, makeItem, openAllGroups } from './__fixtures__/library.ts';
import { availableColumnIds, columnLabel, compactFields, defaultColumnIds } from './columns.ts';
import { formatLength } from './format.ts';
import { ENABLED_MEDIA, enabledMedium, mediumLabel } from './media.ts';
import { LibraryView } from './LibraryView.tsx';

const ARRIVAL = makeItem({
  medium: 'film',
  title: 'Arrival',
  status: 'backlog',
  length: 116,
  creators: ['Denis Villeneuve'],
});

const FILMS = {
  ...LIBRARY,
  medium: 'film' as const,
  total: 1,
  groups: [{ key: 'backlog', label: 'Backlog', count: 1, items: [ARRIVAL] }],
};

function renderFilms(width: number) {
  stubViewport(width);
  openAllGroups(FILMS);
  return render(
    <MemoryRouter>
      <LibraryView library={FILMS} medium="film" layout="table" />
    </MemoryRouter>,
  );
}

describe('film columns (stage 26)', () => {
  it('enables the Movies chip', () => {
    expect(ENABLED_MEDIA).toEqual(['game', 'book', 'film', 'tv', 'album']);
    expect(enabledMedium('film')).toBe('film');
    expect(enabledMedium('all')).toBeNull();
    expect(mediumLabel('film')).toBe('Movies'); // global observation 2, beta round
  });

  it('gives films director and runtime columns, games keep theirs', () => {
    expect(defaultColumnIds('film')).toContain('creator');
    expect(defaultColumnIds('film')).not.toContain('platform');
    expect(defaultColumnIds('game')).not.toContain('creator');
    expect(columnLabel('creator', 'film')).toBe('Director');
    expect(columnLabel('length', 'film')).toBe('Runtime');
    expect(columnLabel('length', 'game')).toBe('Length');
    expect(compactFields('film')).toEqual(['status', 'enjoyment', 'creator']);
    expect(compactFields('game')).toEqual(['status', 'enjoyment', 'score']);
  });

  it('shows LENGTH in the medium unit', () => {
    expect(formatLength(ARRIVAL)).toBe('116 min');
    expect(formatLength(makeItem({ length: 17.5 }))).toBe('17.5 h');
  });

  it('renders the film table with Director and Runtime', () => {
    renderFilms(1280);
    const headers = screen.getAllByRole('columnheader').map((th) => th.textContent);
    expect(headers).toEqual(expect.arrayContaining(['Director', 'Runtime']));
    const row = screen.getAllByRole('row').find((r) => r.classList.contains('item-row'));
    expect(row).toBeDefined();
    const cells = within(row as HTMLElement).getAllByRole('cell');
    expect(cells.map((cell) => cell.textContent)).toEqual(
      expect.arrayContaining(['Denis Villeneuve', '116 min']),
    );
  });

  it('shows the director on a phone row', () => {
    renderFilms(375);
    expect(screen.getByText('Director')).toBeInTheDocument();
    expect(screen.getByText('Denis Villeneuve')).toBeInTheDocument();
  });
});

describe('availableColumnIds (K.23)', () => {
  it('offers Seasons / Episodes / Tracks only where a MEDIUM has them', () => {
    expect(availableColumnIds('game')).not.toContain('parts');
    expect(availableColumnIds('film')).not.toContain('sections');
    expect(availableColumnIds('album')).toContain('parts');
    expect(availableColumnIds('album')).not.toContain('sections');
    expect(availableColumnIds('tv')).toEqual(expect.arrayContaining(['sections', 'parts']));
    expect(availableColumnIds('book')).toContain('progress');
  });
});
