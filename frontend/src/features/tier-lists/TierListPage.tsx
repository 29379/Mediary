import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';

import { apiRequest } from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import { InlineRename } from '../../shared/ui/InlineRename.tsx';
import { useLeaveMissingPage } from '../../shared/ui/lastPages.ts';
import { scopeDraftOf, scopeOf, type ScopeDraft } from './scope.ts';
import { ScopeFields } from './ScopeFields.tsx';
import { TierBoard } from './TierBoard.tsx';
import { TierEditor } from './TierEditor.tsx';
import {
  confirmDeleteList,
  parseExportResult,
  useCandidates,
  useDeleteTierList,
  usePlace,
  useTierList,
  useTierListEdit,
} from './tierListApi.ts';
import { KIND_LABELS, type TierList } from './types.ts';
import './tier-lists.css';

function ExportButton({ list }: { list: TierList }) {
  const task = useJobTask();
  const result = parseExportResult(task.result?.result);
  return (
    <span className="tier-export">
      <button
        type="button"
        disabled={task.running}
        onClick={() => {
          task.run(() =>
            apiRequest('post', '/api/tier-lists/{list_id}/export', {
              params: { list_id: list.id },
            }),
          );
        }}
      >
        {task.running ? 'Exporting…' : 'Export PNG'}
      </button>
      {result && !task.running && (
        <a href={result.url} download={result.name}>
          Download {result.name}
        </a>
      )}
      {task.error && (
        <span role="alert" className="error">
          Export failed: {task.error.message}
        </span>
      )}
    </span>
  );
}

function ScopeEditor({ list }: { list: TierList }) {
  const edit = useTierListEdit(list.id);
  const [draft, setDraft] = useState<ScopeDraft>(() => scopeDraftOf(list.scope));
  const [problem, setProblem] = useState<string | null>(null);
  const save = () => {
    const parsed = scopeOf(draft);
    if ('error' in parsed) {
      setProblem(parsed.error);
      return;
    }
    setProblem(null);
    edit.mutate(() =>
      apiRequest('patch', '/api/tier-lists/{list_id}', {
        params: { list_id: list.id },
        body: { scope: parsed.scope },
      }),
    );
  };
  return (
    <details className="tier-scope-editor">
      <summary>Scope</summary>
      <ScopeFields draft={draft} onChange={setDraft} />
      <button type="button" disabled={edit.isPending} onClick={save}>
        Save scope
      </button>
      {(problem ?? edit.error) && (
        <p role="alert" className="error">
          {problem ?? edit.error?.message}
        </p>
      )}
    </details>
  );
}

function NameActions({ list }: { list: TierList }) {
  const edit = useTierListEdit(list.id);
  const remove = useDeleteTierList();
  const navigate = useNavigate();
  const error = edit.error ?? remove.error;
  return (
    <span className="tier-name-actions">
      <InlineRename
        name={list.name}
        label="Tier list name"
        disabled={edit.isPending || remove.isPending}
        onRename={(name) => {
          edit.mutate(() =>
            apiRequest('patch', '/api/tier-lists/{list_id}', {
              params: { list_id: list.id },
              body: { name },
            }),
          );
        }}
      />
      <button
        type="button"
        className="danger"
        disabled={remove.isPending}
        onClick={() => {
          if (confirmDeleteList(list.name)) {
            remove.mutate(list.id, { onSuccess: () => void navigate('/tier-lists') });
          }
        }}
      >
        Delete
      </button>
      {error && (
        <span role="alert" className="error">
          {error.message}
        </span>
      )}
    </span>
  );
}

/** `/tier-lists/:listId`: the editor of one TIER LIST or RANKING. */
export function TierListPage() {
  const { listId = '' } = useParams();
  const list = useTierList(listId);
  useLeaveMissingPage(list.error, '/tier-lists');
  const candidates = useCandidates(listId);
  const place = usePlace(listId);
  const [editingTiers, setEditingTiers] = useState(false);

  if (list.isPending) {
    return <p className="page muted">Loading…</p>;
  }
  if (list.error) {
    return (
      <div className="page">
        <p role="alert" className="error">
          Couldn't load the tier list: {list.error.message}
        </p>
        <Link to="/tier-lists">← Tier lists</Link>
      </div>
    );
  }
  const data = list.data;
  return (
    <div className="page tier-page">
      <Link className="tier-back" to="/tier-lists">
        ← Tier lists
      </Link>
      <div className="tier-head">
        <h1>{data.name}</h1>
        <span className="muted">
          {KIND_LABELS[data.kind]} · {data.medium} · {data.placements.length} placed
        </span>
        <span className="tier-actions">
          <NameActions list={data} />
          {data.kind === 'tier_list' && (
            <button
              type="button"
              aria-pressed={editingTiers}
              onClick={() => {
                setEditingTiers((v) => !v);
              }}
            >
              Edit tiers
            </button>
          )}
          <ExportButton list={data} />
        </span>
      </div>
      {editingTiers && data.kind === 'tier_list' && <TierEditor list={data} />}
      <ScopeEditor key={JSON.stringify(data.scope)} list={data} />
      {place.error && (
        <p role="alert" className="error">
          The move failed: {place.error.message}
        </p>
      )}
      {candidates.error && (
        <p role="alert" className="error">
          Couldn't load the tray: {candidates.error.message}
        </p>
      )}
      <TierBoard
        list={data}
        tray={candidates.data ?? []}
        onDrop={(drop) => {
          place.mutate(drop);
        }}
      />
    </div>
  );
}
