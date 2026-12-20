import { useState } from 'react';

import type { EntryOut, LibraryItem } from '../../shared/api/client.ts';
import { useLibrary } from '../library/index.ts';
import { Dialog } from './Dialog.tsx';
import { useMergeEntry } from './entryApi.ts';
import { mergeCandidates } from './merge.ts';

/**
 * Merge this ENTRY (a duplicate) into another of the same MEDIUM (K.10): pick the entry to keep
 * by title, confirm, and everything moves there; this one is deleted.
 */
export function MergeEntryDialog({ entry, onClose }: { entry: EntryOut; onClose: () => void }) {
  const [query, setQuery] = useState('');
  const [target, setTarget] = useState<LibraryItem | null>(null);
  const library = useLibrary({ medium: entry.work.medium });
  const merge = useMergeEntry(entry);
  const found = mergeCandidates(library.data?.groups ?? [], query, entry.id);
  return (
    <Dialog title={`Merge “${entry.work.title}” into…`} onClose={onClose}>
      {target === null ? (
        <>
          <label>
            Entry to keep{' '}
            <input
              type="search"
              autoFocus
              value={query}
              placeholder="Search titles"
              onChange={(event) => {
                setQuery(event.target.value);
              }}
            />
          </label>
          {library.isPending && <p className="muted">Loading…</p>}
          {query.trim() !== '' && !library.isPending && found.length === 0 && (
            <p className="muted">No other entry has that title.</p>
          )}
          <ul className="merge-candidates">
            {found.map((item) => (
              <li key={item.entry_id}>
                <button
                  type="button"
                  onClick={() => {
                    setTarget(item);
                  }}
                >
                  {item.title}
                  {item.release_year !== null && ` (${String(item.release_year)})`}
                </button>
              </li>
            ))}
          </ul>
          <div className="form-actions">
            <button type="button" onClick={onClose}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <>
          <p>
            Everything on “{entry.work.title}” moves to “{target.title}”: sessions with their
            ratings and notes, copies, external IDs, covers (if it has none), 🏆, ❤️, tier-list
            tiles and side-dataset links. Where both have a value, “{target.title}” keeps its own.
            Then “{entry.work.title}” is deleted.
          </p>
          <p className="muted">It can't be undone (the start-up backups still have it).</p>
          {merge.error && (
            <p role="alert" className="error">
              {merge.error.message}
            </p>
          )}
          <div className="form-actions">
            <button
              type="button"
              className="danger"
              disabled={merge.isPending}
              onClick={() => {
                merge.mutate(target.entry_id, { onSuccess: onClose });
              }}
            >
              Merge
            </button>
            <button
              type="button"
              onClick={() => {
                setTarget(null);
              }}
            >
              Back
            </button>
          </div>
        </>
      )}
    </Dialog>
  );
}
