import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { fakeApi } from '../../shared/api/__fixtures__/fakeApi.ts';
import { makeEntry, makeSession } from '../entry/__fixtures__/entry.ts';
import { makeItem } from './__fixtures__/library.ts';
import { NoteCell } from './NoteCell.tsx';
import { newestNote } from './notes.ts';

describe('NoteCell', () => {
  it('opens the whole newest note on a click (stages 11–12 note, round 2)', async () => {
    const full = 'The best ending.\nAnd a second paragraph that the excerpt cut off.';
    const entry = makeEntry({
      id: 'e-1',
      sessions: [
        makeSession({ id: 's-0', sequence: 0, note: 'An older note.' }),
        makeSession({ id: 's-1', sequence: 1, note: full }),
      ],
    });
    const { calls } = fakeApi({ 'GET /api/entries/*': entry });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <NoteCell item={makeItem({ entry_id: 'e-1', note_excerpt: 'The best ending. And a…' })} />
      </QueryClientProvider>,
    );

    const note = screen.getByRole('button', { name: /The best ending/ });
    expect(note).toHaveAttribute('aria-expanded', 'false');
    expect(calls).toHaveLength(0); // fetched only when opened

    fireEvent.click(note);
    expect(note).toHaveAttribute('aria-expanded', 'true');
    expect(await screen.findByText(/second paragraph/)).toBeTruthy();
  });

  it('picks the newest session with a note', () => {
    expect(
      newestNote([
        { sequence: 0, note: 'old' },
        { sequence: 2, note: '  ' },
        { sequence: 1, note: 'newer' },
      ]),
    ).toBe('newer');
    expect(newestNote([{ sequence: 0, note: null }])).toBeNull();
  });
});
