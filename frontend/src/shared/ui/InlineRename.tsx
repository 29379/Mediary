import { useState } from 'react';

import { renamedTo } from './rename.ts';

/**
 * A "Rename" button that turns into a name field with Save / Cancel. `onRename` gets the trimmed
 * new name; an empty or unchanged name just closes the field.
 */
export function InlineRename({
  name,
  label,
  disabled = false,
  onRename,
}: {
  name: string;
  /** What is renamed, for the field's accessible name ("Tier list name", …). */
  label: string;
  disabled?: boolean;
  onRename: (name: string) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  if (draft === null) {
    return (
      <button
        type="button"
        disabled={disabled}
        onClick={() => {
          setDraft(name);
        }}
      >
        Rename
      </button>
    );
  }
  const close = () => {
    setDraft(null);
  };
  return (
    <form
      className="inline-rename"
      aria-label={`Rename ${label.toLowerCase()}`}
      onSubmit={(event) => {
        event.preventDefault();
        const next = renamedTo(name, draft);
        if (next !== null) {
          onRename(next);
        }
        close();
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          close();
        }
      }}
    >
      <input
        aria-label={label}
        value={draft}
        autoFocus
        onChange={(event) => {
          setDraft(event.target.value);
        }}
      />
      <button type="submit" disabled={disabled}>
        Save
      </button>
      <button type="button" onClick={close}>
        Cancel
      </button>
    </form>
  );
}
