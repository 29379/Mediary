import type { EntryOut } from '../../shared/api/client.ts';
import { deleteConsequences } from './deleteEntry.ts';
import { Dialog } from './Dialog.tsx';

/** Confirms deleting the ENTRY; it names what goes with it. */
export function DeleteEntryDialog({
  entry,
  pending,
  onConfirm,
  onCancel,
}: {
  entry: EntryOut;
  pending: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Dialog title={`Delete “${entry.work.title}”?`} onClose={onCancel}>
      <p>This removes the entry and its work for good, together with:</p>
      <ul>
        {deleteConsequences(entry).map((part) => (
          <li key={part}>{part}</li>
        ))}
      </ul>
      <p className="muted">It can't be undone (the start-up backups still have it).</p>
      <div className="form-actions">
        <button type="button" className="danger" disabled={pending} onClick={onConfirm}>
          Delete entry
        </button>
        <button type="button" autoFocus onClick={onCancel}>
          Cancel
        </button>
      </div>
    </Dialog>
  );
}
