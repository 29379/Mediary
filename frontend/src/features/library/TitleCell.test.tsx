import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import { makeItem } from './__fixtures__/library.ts';
import { TitleCell } from './cells.tsx';
import type { RowActions } from './libraryApi.ts';

const ACTIONS: RowActions = {
  setPriority: vi.fn(),
  setStatus: vi.fn(),
  setRating: vi.fn(),
  togglePin: vi.fn(),
  reorderPins: vi.fn(),
  pending: false,
};

describe('TitleCell (global observation 4, beta round)', () => {
  it('keeps the pin beside both titles, so the two title lines share one left edge', () => {
    const item = makeItem({ title: 'Silent Hill', polish_title: 'Cicha Góra' });
    render(
      <MemoryRouter>
        <TitleCell item={item} actions={ACTIONS} />
      </MemoryRouter>,
    );

    const original = screen.getByRole('link', { name: 'Silent Hill' }).closest('.title');
    const polish = screen.getByText('Cicha Góra');
    const pin = screen.getByRole('button', { name: /pin/i });
    expect(original?.parentElement).toBe(polish.parentElement);
    expect(original?.contains(pin)).toBe(false);
    expect(pin.parentElement).toBe(original?.parentElement?.parentElement);
  });
});
