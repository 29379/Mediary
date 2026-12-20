import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';

import { apiRequest, type LibraryItem } from '../../shared/api/client.ts';
import { ENTRY_KEY } from '../../shared/api/queryKeys.ts';
import { newestNote } from './notes.ts';

/**
 * The note column: a two-line excerpt that opens the whole note in place on a click (round-2
 * note on stages 11–12: the excerpt alone was too small to read). The note comes from the entry,
 * fetched only when opened.
 */
export function NoteCell({ item }: { item: LibraryItem }) {
  const [open, setOpen] = useState(false);
  if (!item.note_excerpt) {
    return null;
  }
  return (
    <button
      type="button"
      className={open ? 'note note-open' : 'note'}
      aria-expanded={open}
      title={open ? 'Show less' : 'Show the whole note'}
      onClick={(event) => {
        event.stopPropagation(); // not a row selection
        setOpen((current) => !current);
      }}
    >
      {open ? <FullNote entryId={item.entry_id} excerpt={item.note_excerpt} /> : item.note_excerpt}
    </button>
  );
}

function FullNote({ entryId, excerpt }: { entryId: string; excerpt: string }) {
  const entry = useQuery({
    queryKey: [ENTRY_KEY, entryId],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/entries/{entry_id}', { params: { entry_id: entryId }, signal }),
  });
  return (entry.data ? newestNote(entry.data.sessions) : null) ?? excerpt;
}
