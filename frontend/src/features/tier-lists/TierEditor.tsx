import { useState, type FormEvent } from 'react';

import { apiRequest } from '../../shared/api/client.ts';
import { useTierListEdit } from './tierListApi.ts';
import { draftError, movedTierIds, NEW_TIER, tierPatch, type TierDraft } from './tiers.ts';
import type { Tier, TierList } from './types.ts';

type Edit = ReturnType<typeof useTierListEdit>;

function TierFields({
  draft,
  onChange,
  name,
}: {
  draft: TierDraft;
  onChange: (draft: TierDraft) => void;
  name: string;
}) {
  return (
    <>
      <label>
        Label{' '}
        <input
          aria-label={`${name} label`}
          required
          size={8}
          value={draft.label}
          onChange={(e) => {
            onChange({ ...draft, label: e.target.value });
          }}
        />
      </label>
      <label>
        Colour{' '}
        <input
          aria-label={`${name} colour`}
          type="color"
          value={draft.colour}
          onChange={(e) => {
            onChange({ ...draft, colour: e.target.value });
          }}
        />
      </label>
    </>
  );
}

function TierRow({
  list,
  tier,
  index,
  count,
  edit,
}: {
  list: TierList;
  tier: Tier;
  index: number;
  count: number;
  edit: Edit;
}) {
  const [draft, setDraft] = useState<TierDraft>({ label: tier.label, colour: tier.colour });
  const [problem, setProblem] = useState<string | null>(null);
  const params = { list_id: list.id, tier_id: tier.id };
  const patch = tierPatch(tier, draft);
  const save = (event: FormEvent) => {
    event.preventDefault();
    const error = draftError(draft);
    setProblem(error);
    if (error === null && patch !== null) {
      edit.mutate(() =>
        apiRequest('patch', '/api/tier-lists/{list_id}/tiers/{tier_id}', { params, body: patch }),
      );
    }
  };
  const move = (to: number) => {
    edit.mutate(() =>
      apiRequest('put', '/api/tier-lists/{list_id}/tiers/order', {
        params: { list_id: list.id },
        body: { tier_ids: movedTierIds(list.tiers, index, to) },
      }),
    );
  };
  return (
    <li>
      <form className="tier-edit-row" aria-label={`Tier ${tier.label}`} onSubmit={save}>
        <TierFields draft={draft} onChange={setDraft} name={`Tier ${tier.label}`} />
        <button type="submit" disabled={edit.isPending || patch === null}>
          Save
        </button>
        <button
          type="button"
          aria-label={`Move tier ${tier.label} up`}
          disabled={edit.isPending || index === 0}
          onClick={() => {
            move(index - 1);
          }}
        >
          ↑
        </button>
        <button
          type="button"
          aria-label={`Move tier ${tier.label} down`}
          disabled={edit.isPending || index === count - 1}
          onClick={() => {
            move(index + 1);
          }}
        >
          ↓
        </button>
        <button
          type="button"
          aria-label={`Delete tier ${tier.label}`}
          disabled={edit.isPending}
          onClick={() => {
            edit.mutate(() =>
              apiRequest('delete', '/api/tier-lists/{list_id}/tiers/{tier_id}', { params }),
            );
          }}
        >
          Delete
        </button>
        {problem && (
          <span role="alert" className="error">
            {problem}
          </span>
        )}
      </form>
    </li>
  );
}

function AddTier({ list, edit }: { list: TierList; edit: Edit }) {
  const [draft, setDraft] = useState<TierDraft>(NEW_TIER);
  const [problem, setProblem] = useState<string | null>(null);
  const add = (event: FormEvent) => {
    event.preventDefault();
    const error = draftError(draft);
    setProblem(error);
    if (error === null) {
      edit.mutate(
        () =>
          apiRequest('post', '/api/tier-lists/{list_id}/tiers', {
            params: { list_id: list.id },
            body: { label: draft.label.trim(), colour: draft.colour.toLowerCase() },
          }),
        {
          onSuccess: () => {
            setDraft(NEW_TIER);
          },
        },
      );
    }
  };
  return (
    <form className="tier-edit-row" aria-label="Add a tier" onSubmit={add}>
      <TierFields draft={draft} onChange={setDraft} name="New tier" />
      <button type="submit" disabled={edit.isPending}>
        Add tier
      </button>
      {problem && (
        <span role="alert" className="error">
          {problem}
        </span>
      )}
    </form>
  );
}

/** Tier labels, colours and order; deleting a tier sends its tiles back to the tray. */
export function TierEditor({ list }: { list: TierList }) {
  const edit = useTierListEdit(list.id);
  const tiers = [...list.tiers].sort((a, b) => a.position - b.position);
  return (
    <section className="tier-editor" aria-label="Edit tiers">
      <ol className="tier-edit-list">
        {tiers.map((tier, index) => (
          // The key includes the saved values, so a saved edit resets the row's draft.
          <TierRow
            key={`${tier.id}:${tier.label}:${tier.colour}`}
            list={list}
            tier={tier}
            index={index}
            count={tiers.length}
            edit={edit}
          />
        ))}
      </ol>
      <AddTier list={list} edit={edit} />
      {edit.error && (
        <p role="alert" className="error">
          {edit.error.message}
        </p>
      )}
    </section>
  );
}
