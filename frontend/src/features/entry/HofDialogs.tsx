import { useState } from 'react';

import type { HofConflict, HofItemOut, Medium } from '../../shared/api/client.ts';
import { slotsTitle } from '../settings/hofCaps.ts';
import { Dialog } from './Dialog.tsx';
import { useHallOfFame, type HofPrompt } from './entryApi.ts';
import { trimNeeded, type HofTarget } from './hof.ts';

/** The id a removal needs: the entry for 🏆, the session for ❤️. */
function itemId(target: HofTarget, item: HofItemOut): string {
  return target.kind === 'all_time' ? item.entry_id : (item.session_id ?? item.entry_id);
}

function listName(target: HofTarget, periodName: string | null): string {
  return target.kind === 'all_time' ? 'the 🏆 all-time list' : `❤️ ${periodName ?? 'favourites'}`;
}

/** The list is full: choose the item to remove; the add is sent again with it. */
function FullDialog({
  prompt,
  pending,
  onReplace,
  onCancel,
}: {
  prompt: HofPrompt;
  pending: boolean;
  onReplace: (replaceId: string) => void;
  onCancel: () => void;
}) {
  const [choice, setChoice] = useState<string | null>(null);
  const { target, conflict } = prompt;
  return (
    <Dialog title={`${capitalise(listName(target, null))} is full`} onClose={onCancel}>
      <p>{conflict.message}</p>
      <CapLine conflict={conflict} />
      <p>Choose the one to remove:</p>
      <ul className="dialog-choices">
        {conflict.candidates.map((item) => {
          const id = itemId(target, item);
          return (
            <li key={id}>
              <label>
                <input
                  type="radio"
                  name="hof-replace"
                  checked={choice === id}
                  onChange={() => {
                    setChoice(id);
                  }}
                />
                {String(item.position + 1)}. {item.title}
              </label>
            </li>
          );
        })}
      </ul>
      <div className="form-actions">
        <button
          type="button"
          className="primary"
          disabled={choice === null || pending}
          onClick={() => {
            if (choice !== null) {
              onReplace(choice);
            }
          }}
        >
          Replace and add
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </Dialog>
  );
}

/** "❤️ 4 / 4 · 16 played → 4 slots" (stage 45: a PERIOD's cap follows what was played). */
function CapLine({ conflict }: { conflict: HofConflict }) {
  const used = conflict.candidates.length;
  const prefix = conflict.n === null || conflict.n === undefined ? '🏆' : '❤️';
  return (
    <p className="muted">
      {prefix} {used} / {conflict.cap}
      {conflict.n !== null &&
        conflict.n !== undefined &&
        ` · ${slotsTitle(conflict.n, conflict.cap)}`}
    </p>
  );
}

function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** The list is OVER CAP (from an import): remove enough items, then the add is tried again.
 * A trim-only prompt (a session edit left the list over its cap, stage 49) adds nothing after. */
export function TrimDialog({
  prompt,
  medium,
  pending,
  onTrim,
  onCancel,
}: {
  prompt: HofPrompt;
  medium: Medium;
  pending: boolean;
  onTrim: (removeIds: readonly string[]) => void;
  onCancel: () => void;
}) {
  const [selected, setSelected] = useState<readonly string[]>([]);
  const hof = useHallOfFame(medium, true);
  const { target, conflict } = prompt;
  const periodName =
    prompt.periodName ??
    (target.kind === 'period'
      ? (hof.data?.periods.find((period) => period.period_id === target.periodId)?.period_name ??
        null)
      : null);
  const need = trimNeeded(conflict.candidates.length, conflict.cap);
  const toggle = (id: string) => {
    setSelected((old) => (old.includes(id) ? old.filter((x) => x !== id) : [...old, id]));
  };
  return (
    <Dialog
      title={`${capitalise(listName(target, periodName))} is over its cap`}
      onClose={onCancel}
    >
      <p>{conflict.message}</p>
      <CapLine conflict={conflict} />
      <p>
        It holds {conflict.candidates.length} of {conflict.cap}. Remove at least {need} to bring it
        back within the cap.
      </p>
      <ul className="dialog-choices">
        {conflict.candidates.map((item) => {
          const id = itemId(target, item);
          return (
            <li key={id}>
              <label>
                <input
                  type="checkbox"
                  checked={selected.includes(id)}
                  onChange={() => {
                    toggle(id);
                  }}
                />
                {String(item.position + 1)}. {item.title}
              </label>
            </li>
          );
        })}
      </ul>
      <div className="form-actions">
        <button
          type="button"
          className="primary"
          disabled={selected.length < need || selected.length === 0 || pending}
          onClick={() => {
            onTrim(selected);
          }}
        >
          Remove {selected.length}
          {prompt.trimOnly ? '' : ' and add'}
        </button>
        <button type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </Dialog>
  );
}

export function HofConflictDialog({
  prompt,
  medium,
  pending,
  onReplace,
  onTrim,
  onCancel,
}: {
  prompt: HofPrompt;
  medium: Medium;
  pending: boolean;
  onReplace: (replaceId: string) => void;
  onTrim: (removeIds: readonly string[]) => void;
  onCancel: () => void;
}) {
  return prompt.conflict.reason === 'full' ? (
    <FullDialog prompt={prompt} pending={pending} onReplace={onReplace} onCancel={onCancel} />
  ) : (
    <TrimDialog
      prompt={prompt}
      medium={medium}
      pending={pending}
      onTrim={onTrim}
      onCancel={onCancel}
    />
  );
}
