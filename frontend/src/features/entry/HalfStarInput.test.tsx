import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { HalfStarInput } from './HalfStarInput.tsx';

function Harness({
  initial,
  onChange,
}: {
  initial: number | null;
  onChange: (v: number | null) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <HalfStarInput
      label="Quality"
      value={value}
      onChange={(next) => {
        setValue(next);
        onChange(next);
      }}
    />
  );
}

describe('HalfStarInput', () => {
  it('picks half and whole stars by clicking the halves', () => {
    const onChange = vi.fn();
    render(<Harness initial={null} onChange={onChange} />);
    fireEvent.click(screen.getByRole('button', { name: 'Quality 2.5' }));
    expect(onChange).toHaveBeenLastCalledWith(2.5);
    expect(screen.getByRole('slider', { name: 'Quality' })).toHaveAttribute(
      'aria-valuetext',
      '2.5 of 5 stars',
    );
    expect(screen.getByRole('button', { name: 'Quality 2.5' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    fireEvent.click(screen.getByRole('button', { name: 'Quality 4' }));
    expect(onChange).toHaveBeenLastCalledWith(4);
  });

  it('clears when the chosen value is clicked again', () => {
    const onChange = vi.fn();
    render(<Harness initial={3} onChange={onChange} />);
    fireEvent.click(screen.getByRole('button', { name: 'Quality 3' }));
    expect(onChange).toHaveBeenLastCalledWith(null);
    expect(screen.getByRole('slider')).toHaveAttribute('aria-valuetext', 'Not rated');
  });

  it('steps by half a star with the arrow keys and clears with Delete', () => {
    const onChange = vi.fn();
    render(<Harness initial={null} onChange={onChange} />);
    const slider = screen.getByRole('slider', { name: 'Quality' });
    fireEvent.keyDown(slider, { key: 'ArrowRight' });
    fireEvent.keyDown(slider, { key: 'ArrowRight' });
    fireEvent.keyDown(slider, { key: 'ArrowUp' });
    expect(onChange).toHaveBeenLastCalledWith(1.5);
    fireEvent.keyDown(slider, { key: 'ArrowLeft' });
    expect(onChange).toHaveBeenLastCalledWith(1);
    fireEvent.keyDown(slider, { key: 'Delete' });
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it('draws the filled, half and empty stars', () => {
    const { container } = render(<HalfStarInput label="Q" value={3.5} onChange={vi.fn()} />);
    const fills = [...container.querySelectorAll('.star')].map((star) => star.className);
    expect(fills).toEqual([
      'star star-full',
      'star star-full',
      'star star-full',
      'star star-half',
      'star star-empty',
    ]);
  });
});
