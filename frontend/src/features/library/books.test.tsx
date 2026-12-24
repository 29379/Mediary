import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import { LIBRARY, makeItem, openAllGroups } from './__fixtures__/library.ts';
import { columnLabel, compactFields, defaultColumnIds } from './columns.ts';
import { breakdownLength, formatLength } from './format.ts';
import { COVER_RATIO, ENABLED_MEDIA, enabledMedium } from './media.ts';
import { LibraryView } from './LibraryView.tsx';

const HOBBIT = makeItem({
  medium: 'book',
  title: 'The Hobbit',
  status: 'backlog',
  length: 310,
  creators: ['J.R.R. Tolkien'],
});

const BOOKS = {
  ...LIBRARY,
  medium: 'book' as const,
  total: 1,
  groups: [{ key: 'backlog', label: 'Backlog', count: 1, items: [HOBBIT] }],
};

function renderBooks(width: number) {
  stubViewport(width);
  openAllGroups(BOOKS);
  return render(
    <MemoryRouter>
      <LibraryView library={BOOKS} medium="book" layout="table" />
    </MemoryRouter>,
  );
}

describe('book columns (stage 36)', () => {
  it('enables the Books chip with 2:3 covers', () => {
    expect(ENABLED_MEDIA).toContain('book');
    expect(enabledMedium('book')).toBe('book');
    expect(COVER_RATIO.book).toBe('2 / 3');
  });

  it('gives books author and pages columns; games keep theirs', () => {
    expect(defaultColumnIds('book')).toEqual(expect.arrayContaining(['creator', 'length']));
    expect(defaultColumnIds('book')).not.toContain('platform');
    expect(defaultColumnIds('book')).not.toContain('parts');
    expect(columnLabel('creator', 'book')).toBe('Author');
    expect(columnLabel('length', 'book')).toBe('Pages');
    expect(columnLabel('creator', 'game')).toBe('Developer');
    expect(compactFields('book')).toEqual(['status', 'enjoyment', 'creator']);
    expect(formatLength(HOBBIT)).toBe('310 pages');
  });

  it('renders the book table with Author and Pages', () => {
    renderBooks(1280);
    const headers = screen.getAllByRole('columnheader').map((th) => th.textContent);
    expect(headers).toEqual(expect.arrayContaining(['Author', 'Pages']));
    const row = screen.getAllByRole('row').find((r) => r.classList.contains('item-row'));
    expect(row).toBeDefined();
    const cells = within(row as HTMLElement).getAllByRole('cell');
    expect(cells.map((cell) => cell.textContent)).toEqual(
      expect.arrayContaining(['J.R.R. Tolkien', '310 pages']),
    );
  });

  it('shows the author on a phone row', () => {
    renderBooks(375);
    expect(screen.getByText('Author')).toBeInTheDocument();
    expect(screen.getByText('J.R.R. Tolkien')).toBeInTheDocument();
  });

  it('shows pages next to the hours the score counts (S36.2, beta round)', () => {
    const book = makeItem({ medium: 'book', length: 310 });
    const counted = { ...book.breakdown, est_hours: 7.75, length_estimated: false };
    expect(breakdownLength({ ...book, breakdown: counted })).toBe('310 pages ≈ 7.75 h');
    const game = makeItem({ medium: 'game', length: 10 });
    expect(breakdownLength(game)).toBe('10 h');
    const unknown = { ...book, length: null, breakdown: { ...counted, length_estimated: true } };
    expect(breakdownLength(unknown)).toBe('7.75 h (median, ?)');
  });
});
