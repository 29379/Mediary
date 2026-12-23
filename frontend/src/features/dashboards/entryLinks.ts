// Whether dashboard items link to my entry pages: off on a friend's preset page (stage 42),
// where the items are the friend's entries.
import { createContext, useContext } from 'react';

export const EntryLinksContext = createContext(true);

export function useEntryLinks(): boolean {
  return useContext(EntryLinksContext);
}
