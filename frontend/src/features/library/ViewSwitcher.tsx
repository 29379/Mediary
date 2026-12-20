import { useCallback, useRef, useState, type FormEvent } from 'react';

import type { ViewOut } from '../../shared/api/client.ts';
import { InlineRename } from '../../shared/ui/InlineRename.tsx';
import { useDismiss } from '../../shared/ui/useDismiss.ts';

function SaveAsForm({
  initialName,
  onSave,
  onClose,
}: {
  initialName: string;
  onSave: (name: string) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(initialName);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (name.trim() !== '') {
      onSave(name.trim());
      onClose();
    }
  };
  return (
    <form className="popover menu-panel save-as" aria-label="Save view as" onSubmit={submit}>
      <label>
        View name{' '}
        <input
          value={name}
          autoFocus
          onChange={(event) => {
            setName(event.target.value);
          }}
        />
      </label>
      <div className="form-actions">
        <button type="submit" disabled={name.trim() === ''}>
          Save
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** Pick a saved VIEW; save changes to it, save them as a new VIEW, rename or delete it. */
export function ViewSwitcher({
  views,
  selected,
  dirty,
  busy,
  onSelect,
  onSave,
  onSaveAs,
  onDiscard,
  onRename,
  onDelete,
}: {
  views: readonly ViewOut[];
  selected: ViewOut | null;
  dirty: boolean;
  busy: boolean;
  onSelect: (viewId: string | null) => void;
  onSave: () => void;
  onSaveAs: (name: string) => void;
  onDiscard: () => void;
  onRename: (name: string) => void;
  onDelete: () => void;
}) {
  const [saving, setSaving] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const close = useCallback(() => {
    setSaving(false);
  }, []);
  useDismiss(saving, wrapper, close);

  return (
    <div className="view-switcher menu" ref={wrapper}>
      <select
        aria-label="View"
        value={selected?.id ?? ''}
        onChange={(event) => {
          onSelect(event.target.value === '' ? null : event.target.value);
        }}
      >
        <option value="">Default view</option>
        {views.map((view) => (
          <option key={view.id} value={view.id}>
            {view.name}
          </option>
        ))}
      </select>
      {dirty && (
        <>
          <span className="muted unsaved">Unsaved changes</span>
          {selected && (
            <button type="button" disabled={busy} onClick={onSave}>
              Save
            </button>
          )}
          <button type="button" disabled={busy} onClick={onDiscard}>
            Discard
          </button>
        </>
      )}
      <button
        type="button"
        aria-expanded={saving}
        disabled={busy}
        onClick={() => {
          setSaving((value) => !value);
        }}
      >
        Save as…
      </button>
      {selected && (
        <>
          <InlineRename
            key={selected.id}
            name={selected.name}
            label="View name"
            disabled={busy}
            onRename={onRename}
          />
          <button
            type="button"
            className="danger"
            disabled={busy}
            onClick={() => {
              if (window.confirm(`Delete the view “${selected.name}”?`)) {
                onDelete();
              }
            }}
          >
            Delete view
          </button>
        </>
      )}
      {saving && (
        <SaveAsForm
          initialName={selected ? `${selected.name} (copy)` : ''}
          onSave={onSaveAs}
          onClose={close}
        />
      )}
    </div>
  );
}
