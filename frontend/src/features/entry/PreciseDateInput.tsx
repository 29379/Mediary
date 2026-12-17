import { useState } from 'react';

import type { DatePrecision } from '../../shared/api/client.ts';
import {
  PRECISIONS,
  PRECISION_LABELS,
  changePrecision,
  fromInputValue,
  toInputValue,
  type PreciseDate,
} from './dates.ts';

const INPUT_TYPE: Record<Exclude<DatePrecision, 'unknown'>, string> = {
  day: 'date',
  month: 'month',
  year: 'number',
};

/** A date with a precision picker: day → a date input, month → a month input, year → a number. */
export function PreciseDateInput({
  label,
  value,
  onChange,
}: {
  label: string;
  value: PreciseDate;
  onChange: (value: PreciseDate) => void;
}) {
  // The text being typed (a half-typed year isn't a date yet).
  const [raw, setRaw] = useState(() => toInputValue(value));

  const onPrecision = (precision: DatePrecision) => {
    const next = changePrecision(value, precision);
    setRaw(toInputValue(next));
    onChange(next);
  };

  const onInput = (text: string) => {
    setRaw(text);
    onChange({ date: fromInputValue(text, value.precision), precision: value.precision });
  };

  return (
    <fieldset className="precise-date">
      <legend>{label}</legend>
      <select
        aria-label={`${label} precision`}
        value={value.precision}
        onChange={(event) => {
          onPrecision(event.target.value as DatePrecision);
        }}
      >
        {PRECISIONS.map((precision) => (
          <option key={precision} value={precision}>
            {PRECISION_LABELS[precision]}
          </option>
        ))}
      </select>
      {value.precision !== 'unknown' && (
        <input
          aria-label={`${label} date`}
          type={INPUT_TYPE[value.precision]}
          value={raw}
          {...(value.precision === 'year'
            ? { min: 1900, max: 2100, step: 1, inputMode: 'numeric' as const, placeholder: 'YYYY' }
            : {})}
          onChange={(event) => {
            onInput(event.target.value);
          }}
        />
      )}
    </fieldset>
  );
}
