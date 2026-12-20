/** The newest THOUGHTS NOTE in full: the one the row's excerpt was cut from. */
export function newestNote(
  sessions: readonly { readonly sequence: number; readonly note: string | null }[],
): string | null {
  const newestFirst = [...sessions].sort((a, b) => b.sequence - a.sequence);
  return newestFirst.find((s) => s.note !== null && s.note.trim() !== '')?.note ?? null;
}
