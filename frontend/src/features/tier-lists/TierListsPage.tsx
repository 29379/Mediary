import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router';

import { apiRequest, type Medium, type Schemas } from '../../shared/api/client.ts';
import { readCurrentMedium } from '../../shared/ui/currentMedium.ts';
import { MEDIUM_CHIPS } from '../library/index.ts';
import { EMPTY_SCOPE, scopeOf, type ScopeDraft } from './scope.ts';
import { ScopeFields } from './ScopeFields.tsx';
import {
  confirmDeleteList,
  detailKey,
  TIER_KEY,
  useDeleteTierList,
  useTierLists,
} from './tierListApi.ts';
import { KIND_LABELS, type TierListKind } from './types.ts';
import './tier-lists.css';

const MEDIA = MEDIUM_CHIPS.flatMap((chip) =>
  chip.enabled && chip.key !== 'all' ? [{ key: chip.key, label: chip.label }] : [],
);

function CreateForm() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const [name, setName] = useState('');
  const [kind, setKind] = useState<TierListKind>('tier_list');
  const [medium, setMedium] = useState<Medium>(() => readCurrentMedium(MEDIA.map((m) => m.key)));
  const [scope, setScope] = useState<ScopeDraft>(EMPTY_SCOPE);
  const [problem, setProblem] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: (body: Schemas['TierListIn']) => apiRequest('post', '/api/tier-lists', { body }),
    onSuccess: async (list) => {
      client.setQueryData(detailKey(list.id), list);
      await client.invalidateQueries({ queryKey: [TIER_KEY, 'list'] });
      void navigate(`/tier-lists/${list.id}`);
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const parsed = scopeOf(scope);
    if ('error' in parsed) {
      setProblem(parsed.error);
      return;
    }
    setProblem(null);
    create.mutate({ name: name.trim(), kind, medium, scope: parsed.scope });
  };
  return (
    <form className="tier-create" aria-label="New tier list" onSubmit={submit}>
      <h2>New</h2>
      <div className="tier-row">
        <label>
          Name{' '}
          <input
            required
            value={name}
            onChange={(e) => {
              setName(e.target.value);
            }}
          />
        </label>
        <label>
          Kind{' '}
          <select
            value={kind}
            onChange={(e) => {
              setKind(e.target.value as TierListKind);
            }}
          >
            {Object.entries(KIND_LABELS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Medium{' '}
          <select
            value={medium}
            onChange={(e) => {
              setMedium(e.target.value as Medium);
            }}
          >
            {MEDIA.map((m) => (
              <option key={m.key} value={m.key}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <ScopeFields draft={scope} onChange={setScope} />
      {(problem ?? create.error) && (
        <p role="alert" className="error">
          {problem ?? create.error?.message}
        </p>
      )}
      <button type="submit" disabled={create.isPending || name.trim() === ''}>
        Create
      </button>
    </form>
  );
}

/** `/tier-lists`: every TIER LIST and RANKING, plus the create form. */
export function TierListsPage() {
  const lists = useTierLists();
  const remove = useDeleteTierList();
  return (
    <div className="page tier-page">
      <h1>Tier lists</h1>
      {lists.isPending && <p className="muted">Loading…</p>}
      {lists.error && (
        <p role="alert" className="error">
          Couldn't load the tier lists: {lists.error.message}
        </p>
      )}
      {lists.data?.length === 0 && <p className="muted">No tier lists or rankings yet.</p>}
      {lists.data && lists.data.length > 0 && (
        <ul className="tier-list-overview">
          {lists.data.map((list) => (
            <li key={list.id}>
              <Link to={`/tier-lists/${list.id}`}>{list.name}</Link>
              <span className="muted">
                {' '}
                · {KIND_LABELS[list.kind]} · {list.medium} · {list.placed} placed
              </span>{' '}
              <button
                type="button"
                className="danger"
                aria-label={`Delete ${list.name}`}
                disabled={remove.isPending}
                onClick={() => {
                  if (confirmDeleteList(list.name)) {
                    remove.mutate(list.id);
                  }
                }}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
      {remove.error && (
        <p role="alert" className="error">
          Couldn't delete: {remove.error.message}
        </p>
      )}
      <CreateForm />
    </div>
  );
}
