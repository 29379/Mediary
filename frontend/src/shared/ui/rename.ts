/** The new name typed over `current`: trimmed; null when it is empty or unchanged. */
export function renamedTo(current: string, typed: string): string | null {
  const name = typed.trim();
  return name === '' || name === current ? null : name;
}
