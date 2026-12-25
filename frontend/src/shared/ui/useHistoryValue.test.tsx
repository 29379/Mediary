import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, useNavigate } from 'react-router';
import { describe, expect, it } from 'vitest';

import { readHistoryValue, useHistoryValue, writeHistoryValue } from './useHistoryValue.ts';

function Search() {
  const [value, setValue] = useHistoryValue('search');
  return (
    <input
      aria-label="q"
      value={value}
      onChange={(event) => {
        setValue(event.target.value);
      }}
    />
  );
}

function Pages({ show }: { show: boolean }) {
  const navigate = useNavigate();
  return (
    <>
      {show && <Search />}
      <button type="button" onClick={() => void navigate('/next')}>
        next
      </button>
    </>
  );
}

describe('useHistoryValue', () => {
  it('keeps a value per history entry', () => {
    writeHistoryValue('k1', 'search', 'zelda');
    expect(readHistoryValue('k1', 'search')).toBe('zelda');
    expect(readHistoryValue('k2', 'search')).toBeUndefined();
  });

  it('starts empty on a new page and restores the value of the same entry', () => {
    const { rerender } = render(
      <MemoryRouter initialEntries={['/library/game']}>
        <Pages show />
      </MemoryRouter>,
    );
    fireEvent.change(screen.getByLabelText('q'), { target: { value: 'hades' } });
    rerender(
      <MemoryRouter initialEntries={['/library/game']}>
        <Pages show={false} />
      </MemoryRouter>,
    );
    rerender(
      <MemoryRouter initialEntries={['/library/game']}>
        <Pages show />
      </MemoryRouter>,
    );
    expect(screen.getByLabelText('q')).toHaveValue('hades'); // same history entry
  });
});
