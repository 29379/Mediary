import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it } from 'vitest';

import { stubViewport } from '../../shared/ui/__fixtures__/matchMedia.ts';
import { LIBRARY, makeItem, openAllGroups } from './__fixtures__/library.ts';
import { LibraryView } from './LibraryView.tsx';

function renderView(layout: 'table' | 'grid' = 'table') {
  return render(
    <MemoryRouter>
      <LibraryView library={LIBRARY} medium="game" layout={layout} />
    </MemoryRouter>,
  );
}

function groupToggle(name: RegExp) {
  return screen.getByRole('button', { name });
}

describe('LibraryView', () => {
  beforeEach(() => {
    openAllGroups();
  });

  it('renders the groups in order with their counts and rows', () => {
    stubViewport(1280);
    renderView();

    const toggles = screen
      .getAllByRole('button', { expanded: true })
      .filter((button) => button.classList.contains('group-toggle'));
    expect(toggles.map((button) => button.textContent)).toEqual([
      '▾🏆 All-time1',
      '▾Backlog2',
      '▾Unreleased1',
    ]);

    const rows = screen.getAllByRole('row').filter((row) => row.classList.contains('item-row'));
    expect(rows.map((row) => within(row).getAllByRole('cell')[1]?.textContent)).toEqual([
      'Outer Wilds',
      'Silent HillCicha Góra',
      'Mystery Game',
      'Future Game',
    ]);
    expect(screen.getByRole('columnheader', { name: 'Enjoyment' })).toBeInTheDocument();
    expect(screen.getByLabelText('All-time list')).toBeInTheDocument();
    expect(document.querySelectorAll('img.cover-thumb')).toHaveLength(4);
  });

  it('collapses and reopens a group', () => {
    stubViewport(1280);
    renderView();

    const backlog = groupToggle(/Backlog/);
    fireEvent.click(backlog);
    expect(backlog).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('Silent Hill')).not.toBeInTheDocument();
    expect(screen.getByText('Outer Wilds')).toBeInTheDocument();

    fireEvent.click(backlog);
    expect(backlog).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Silent Hill')).toBeInTheDocument();
  });

  it('opens the score breakdown and closes it with Escape or an outside click', () => {
    stubViewport(1280);
    renderView();

    const score = screen.getByRole('button', { name: 'Score 15.6, show breakdown' });
    expect(score).toHaveTextContent('15.6?');
    fireEvent.click(score);

    const popover = screen.getByRole('dialog', { name: 'Score breakdown: Mystery Game' });
    expect(
      within(popover).getByRole('rowheader', { name: 'Length' }).parentElement,
    ).toHaveTextContent('Length12 h (median, ?)0.6');
    expect(
      within(popover).getByRole('rowheader', { name: 'Priority' }).parentElement,
    ).toHaveTextContent('Priority10 (not set)15');
    expect(
      within(popover).getByRole('rowheader', { name: 'Score' }).parentElement,
    ).toHaveTextContent('15.6');

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    fireEvent.click(score);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows compact rows (cover + title + 3 fields) under a narrow viewport', () => {
    stubViewport(390);
    renderView();

    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    const backlog = screen.getByRole('region', { name: 'Backlog' });
    const rows = within(backlog).getAllByRole('listitem');
    expect(rows).toHaveLength(2);
    const first = rows[0];
    if (!first) throw new Error('no row');
    expect(first.querySelector('img.cover-thumb')).toBeInTheDocument();
    expect(within(first).getByText('Silent Hill')).toBeInTheDocument();
    expect(first.querySelectorAll('.compact-field')).toHaveLength(3);
    expect(first).toHaveTextContent('Status Backlog');
    expect(first).toHaveTextContent('Score 5');
  });

  it('shows cover tiles in the grid layout', () => {
    stubViewport(1280);
    renderView('grid');

    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    const unreleased = screen.getByRole('region', { name: 'Unreleased' });
    expect(within(unreleased).getByText('Future Game')).toBeInTheDocument();
    expect(within(unreleased).getByText('– · Backlog')).toBeInTheDocument();
    expect(document.querySelector('img.cover-tile')?.getAttribute('src')).toContain('kind=tile');
  });

  it('starts collapsed except In progress, and remembers toggles per medium (S9.1)', () => {
    stubViewport(1280);
    window.localStorage.clear();
    const playing = makeItem({ title: 'Playing Now', status: 'in_progress' });
    const library = {
      ...LIBRARY,
      groups: [
        { key: 'in_progress', label: 'In progress', count: 1, items: [playing] },
        ...LIBRARY.groups,
      ],
    };
    const view = (medium: 'game' | 'film') => (
      <MemoryRouter>
        <LibraryView library={{ ...library, medium }} medium={medium} layout="table" />
      </MemoryRouter>
    );
    const { rerender, unmount } = render(view('game'));

    expect(groupToggle(/In progress/)).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Playing Now')).toBeInTheDocument();
    expect(groupToggle(/Backlog/)).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('Silent Hill')).not.toBeInTheDocument();

    fireEvent.click(groupToggle(/Backlog/));
    expect(screen.getByText('Silent Hill')).toBeInTheDocument();

    rerender(view('film'));
    expect(groupToggle(/Backlog/)).toHaveAttribute('aria-expanded', 'false');

    unmount();
    render(view('game'));
    expect(groupToggle(/Backlog/)).toHaveAttribute('aria-expanded', 'true');
  });
});
