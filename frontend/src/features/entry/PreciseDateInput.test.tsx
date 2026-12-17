import { fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import type { PreciseDate } from './dates.ts';
import { PreciseDateInput } from './PreciseDateInput.tsx';

function Harness({
  initial,
  onChange,
}: {
  initial: PreciseDate;
  onChange: (v: PreciseDate) => void;
}) {
  const [value, setValue] = useState(initial);
  return (
    <PreciseDateInput
      label="Finish"
      value={value}
      onChange={(next) => {
        setValue(next);
        onChange(next);
      }}
    />
  );
}

function precision() {
  return screen.getByRole('combobox', { name: 'Finish precision' });
}

describe('PreciseDateInput', () => {
  it('shows the input matching the precision and truncates on a change', () => {
    const onChange = vi.fn();
    render(<Harness initial={{ date: '2023-03-12', precision: 'day' }} onChange={onChange} />);
    expect(screen.getByLabelText('Finish date')).toHaveAttribute('type', 'date');
    expect(screen.getByLabelText('Finish date')).toHaveValue('2023-03-12');

    fireEvent.change(precision(), { target: { value: 'month' } });
    expect(onChange).toHaveBeenLastCalledWith({ date: '2023-03-01', precision: 'month' });
    expect(screen.getByLabelText('Finish date')).toHaveAttribute('type', 'month');
    expect(screen.getByLabelText('Finish date')).toHaveValue('2023-03');

    fireEvent.change(precision(), { target: { value: 'year' } });
    expect(onChange).toHaveBeenLastCalledWith({ date: '2023-01-01', precision: 'year' });
    expect(screen.getByLabelText('Finish date')).toHaveValue(2023);
  });

  it('reads a typed month and year back as API dates', () => {
    const onChange = vi.fn();
    render(<Harness initial={{ date: null, precision: 'month' }} onChange={onChange} />);
    fireEvent.change(screen.getByLabelText('Finish date'), { target: { value: '2021-11' } });
    expect(onChange).toHaveBeenLastCalledWith({ date: '2021-11-01', precision: 'month' });

    fireEvent.change(precision(), { target: { value: 'year' } });
    fireEvent.change(screen.getByLabelText('Finish date'), { target: { value: '19' } });
    expect(onChange).toHaveBeenLastCalledWith({ date: null, precision: 'year' });
    fireEvent.change(screen.getByLabelText('Finish date'), { target: { value: '1998' } });
    expect(onChange).toHaveBeenLastCalledWith({ date: '1998-01-01', precision: 'year' });
  });

  it('hides the date for an unknown precision and clears it', () => {
    const onChange = vi.fn();
    render(<Harness initial={{ date: '2023-03-12', precision: 'day' }} onChange={onChange} />);
    fireEvent.change(precision(), { target: { value: 'unknown' } });
    expect(onChange).toHaveBeenLastCalledWith({ date: null, precision: 'unknown' });
    expect(screen.queryByLabelText('Finish date')).not.toBeInTheDocument();
  });
});
