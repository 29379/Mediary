// The dynamic ❤️ cap (stage 45, ADR-0020), as the server computes it
// (backend `hall_of_fame.rules.period_cap`): clamp(ceil(played / step), min, max).

export interface PeriodCapRule {
  readonly period_step: number;
  readonly period_min: number;
  readonly period_max: number;
}

export function periodCap(played: number, rule: PeriodCapRule): number {
  const raw = Math.ceil(played / rule.period_step);
  return Math.max(rule.period_min, Math.min(rule.period_max, raw));
}

/** "16 played → 4 slots" (the verb follows the MEDIUM: watched, read, listened). */
export function capExample(played: number, rule: PeriodCapRule, verb = 'played'): string {
  return slotsTitle(played, periodCap(played, rule), verb);
}

/** What's wrong with a rule, or null (the server answers 422 for the same). */
export function ruleError(rule: PeriodCapRule & { readonly all_time: number }): string | null {
  const whole = (n: number) => Number.isInteger(n) && n >= 1;
  if (![rule.all_time, rule.period_step, rule.period_min, rule.period_max].every(whole)) {
    return 'Every number must be a whole number of at least 1.';
  }
  if (rule.period_min > rule.period_max) {
    return 'The minimum must not be above the maximum.';
  }
  return null;
}

/** The hover title next to a "❤️ used / cap" count: "16 played → 4 slots". */
export function slotsTitle(played: number, cap: number, verb = 'played'): string {
  return `${String(played)} ${verb} → ${String(cap)} ${cap === 1 ? 'slot' : 'slots'}`;
}
