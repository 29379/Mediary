import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import { HitImage } from '../quick-add/WorkSearch.tsx';
import { LIBRARY, makeItem, openAllGroups } from './__fixtures__/library.ts';
import { COLUMNS, columnLabel, compactFields, defaultColumnIds } from './columns.ts';
import { formatLength } from './format.ts';
import { COVER_RATIO, ENABLED_MEDIA, enabledMedium } from './media.ts';
import { LibraryView } from './LibraryView.tsx';

const OK_COMPUTER = makeItem({
  medium: 'album',
  title: 'OK Computer',
  status: 'backlog',
  length: 53,
  parts: 12,
  creators: ['Radiohead'],
});

const ALBUMS = {
  ...LIBRARY,
  medium: 'album' as const,
  total: 1,
  groups: [{ key: 'backlog', label: 'Backlog', count: 1, items: [OK_COMPUTER] }],
};

function renderAlbums(width: number) {
  stubViewport(width);
  openAllGroups(ALBUMS);
  return render(
    <MemoryRouter>
      <LibraryView library={ALBUMS} medium="album" layout="table" />
    </MemoryRouter>,
  );
}

describe('album columns (stage 34)', () => {
  it('enables the Albums chip with square covers', () => {
    expect(ENABLED_MEDIA).toContain('album');
    expect(enabledMedium('album')).toBe('album');
    expect(COVER_RATIO.album).toBe('1 / 1');
  });

  it('gives albums artist, tracks and runtime columns; games and films keep theirs', () => {
    expect(defaultColumnIds('album')).toEqual(
      expect.arrayContaining(['creator', 'parts', 'length']),
    );
    expect(defaultColumnIds('album')).not.toContain('platform');
    expect(defaultColumnIds('game')).not.toContain('parts');
    expect(defaultColumnIds('film')).not.toContain('parts');
    expect(columnLabel('creator', 'album')).toBe('Artist');
    expect(columnLabel('parts', 'album')).toBe('Tracks');
    expect(columnLabel('length', 'album')).toBe('Runtime');
    expect(columnLabel('parts', 'game')).toBe(COLUMNS.parts.label);
    expect(compactFields('album')).toEqual(['status', 'enjoyment', 'creator']);
    expect(formatLength(OK_COMPUTER)).toBe('53 min');
  });

  it('renders the album table with Artist, Tracks and Runtime', () => {
    renderAlbums(1280);
    const headers = screen.getAllByRole('columnheader').map((th) => th.textContent);
    expect(headers).toEqual(expect.arrayContaining(['Artist', 'Tracks', 'Runtime']));
    const row = screen.getAllByRole('row').find((r) => r.classList.contains('item-row'));
    expect(row).toBeDefined();
    const cells = within(row as HTMLElement).getAllByRole('cell');
    expect(cells.map((cell) => cell.textContent)).toEqual(
      expect.arrayContaining(['Radiohead', '12', '53 min']),
    );
  });

  it('shows the artist on a phone row', () => {
    renderAlbums(375);
    expect(screen.getByText('Artist')).toBeInTheDocument();
    expect(screen.getByText('Radiohead')).toBeInTheDocument();
  });
});

describe('search hit pictures', () => {
  it('fall back to the empty frame when the image is missing', () => {
    const url = 'https://coverartarchive.org/release-group/x/front-250';
    const { container } = render(<HitImage url={url} fallback={<span data-testid="no-cover" />} />);
    const image = container.querySelector('img');
    expect(image?.getAttribute('src')).toBe(url);
    fireEvent.error(image as HTMLImageElement);
    expect(container.querySelector('img')).toBeNull();
    expect(screen.getByTestId('no-cover')).toBeInTheDocument();
  });
});
