// Dates with a precision (README §5): day / month / year / unknown. The API stores a year as
// 1 Jan and a month as its 1st; an unknown date has no value.
import type { DatePrecision } from '../../shared/api/client.ts';

export const PRECISIONS: readonly DatePrecision[] = ['day', 'month', 'year', 'unknown'];

export const PRECISION_LABELS: Record<DatePrecision, string> = {
  day: 'Day',
  month: 'Month',
  year: 'Year',
  unknown: 'Unknown',
};

export interface PreciseDate {
  readonly date: string | null;
  readonly precision: DatePrecision;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

function parts(date: string): [string, string, string] {
  const [year = '', month = '01', day = '01'] = date.split('-');
  return [year, month, day];
}

/** Cuts an ISO date down to a precision: 2023-03-12 → 2023-03-01 (month) → 2023-01-01 (year). */
export function truncateDate(date: string, precision: DatePrecision): string | null {
  const [year, month, day] = parts(date);
  switch (precision) {
    case 'day':
      return `${year}-${month}-${day}`;
    case 'month':
      return `${year}-${month}-01`;
    case 'year':
      return `${year}-01-01`;
    case 'unknown':
      return null;
  }
}

/** A precision change keeps what is still known; an unknown date stays empty. */
export function changePrecision(value: PreciseDate, precision: DatePrecision): PreciseDate {
  return {
    date: value.date === null ? null : truncateDate(value.date, precision),
    precision,
  };
}

/** The value for the precision's input: `type=date` (YYYY-MM-DD), `type=month` (YYYY-MM) or a year. */
export function toInputValue(value: PreciseDate): string {
  if (value.date === null) {
    return '';
  }
  const [year, month, day] = parts(value.date);
  switch (value.precision) {
    case 'day':
      return `${year}-${month}-${day}`;
    case 'month':
      return `${year}-${month}`;
    case 'year':
      return year;
    case 'unknown':
      return '';
  }
}

/** Reads the input back into an ISO date; empty or malformed input means no date. */
export function fromInputValue(raw: string, precision: DatePrecision): string | null {
  const text = raw.trim();
  switch (precision) {
    case 'day':
      return /^\d{4}-\d{2}-\d{2}$/.test(text) ? text : null;
    case 'month':
      return /^\d{4}-\d{2}$/.test(text) ? `${text}-01` : null;
    case 'year':
      return /^\d{4}$/.test(text) ? `${text}-01-01` : null;
    case 'unknown':
      return null;
  }
}

/** Shown at its precision: "12 Mar 2023", "Mar 2023", "2023"; no date → null. */
export function formatPreciseDate(value: PreciseDate): string | null {
  if (value.date === null || value.precision === 'unknown') {
    return null;
  }
  const [year, month, day] = parts(value.date);
  const monthName = MONTHS[Number(month) - 1] ?? month;
  switch (value.precision) {
    case 'day':
      return `${String(Number(day))} ${monthName} ${year}`;
    case 'month':
      return `${monthName} ${year}`;
    case 'year':
      return year;
  }
}
