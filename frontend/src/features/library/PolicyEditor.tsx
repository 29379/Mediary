import {
  DndContext,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core';
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { useReducer, useState, type Dispatch } from 'react';

import {
  apiRequest,
  type GroupRule,
  type HofTier,
  type LibraryItem,
  type Medium,
  type PolicyOut,
  type SortField,
  type Status,
} from '../../shared/api/client.ts';
import { STATUS_LABELS, formatNumber } from './format.ts';
import {
  LIBRARY_KEY,
  POLICIES_KEY,
  POLICY_DEFAULTS_KEY,
  useApiTask,
  VIEWS_PREFIX,
} from './libraryApi.ts';
import { ITEM_NOUN } from './media.ts';
import {
  SORT_FIELD_LABELS,
  WEIGHT_SLIDERS,
  draftFromPolicy,
  draftProblems,
  draftReducer,
  groupLabelFor,
  isDirty,
  previewBreakdown,
  usesRating,
  type DraftAction,
  type PolicyDraft,
} from './policyEditor.ts';

const STATUSES = Object.keys(STATUS_LABELS) as Status[];
const SORT_FIELDS = Object.keys(SORT_FIELD_LABELS) as SortField[];
const HOF_LABELS: Record<HofTier, string> = {
  all_time: '🏆 All-time',
  period: '❤️ Period favourite',
};

function TriState({
  label,
  value,
  onChange,
}: {
  label: string;
  value: boolean | null | undefined;
  onChange: (value: boolean | null) => void;
}) {
  return (
    <label className="rule-field">
      {label}{' '}
      <select
        value={value === true ? 'yes' : value === false ? 'no' : ''}
        onChange={(event) => {
          const next = event.target.value;
          onChange(next === '' ? null : next === 'yes');
        }}
      >
        <option value="">any</option>
        <option value="yes">yes</option>
        <option value="no">no</option>
      </select>
    </label>
  );
}

function RuleRow({
  rule,
  index,
  count,
  dispatch,
}: {
  rule: GroupRule;
  index: number;
  count: number;
  dispatch: Dispatch<DraftAction>;
}) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition } =
    useSortable({ id: rule.key });
  const update = (patch: Partial<GroupRule>) => {
    dispatch({ type: 'updateRule', index, patch });
  };
  const name = rule.label || `Group ${String(index + 1)}`;
  const statuses = rule.status ?? [];
  return (
    <li
      ref={setNodeRef}
      className="rule"
      style={{ transform: CSS.Translate.toString(transform), transition }}
    >
      <div className="rule-head">
        <button
          type="button"
          className="drag-handle"
          ref={setActivatorNodeRef}
          aria-label={`Drag ${name}`}
          {...attributes}
          {...listeners}
        >
          ⠿
        </button>
        <input
          aria-label={`Group ${String(index + 1)} label`}
          value={rule.label}
          onChange={(event) => {
            update({ label: event.target.value });
          }}
        />
        <button
          type="button"
          aria-label={`Move ${name} up`}
          disabled={index === 0}
          onClick={() => {
            dispatch({ type: 'moveRule', from: index, to: index - 1 });
          }}
        >
          ↑
        </button>
        <button
          type="button"
          aria-label={`Move ${name} down`}
          disabled={index === count - 1}
          onClick={() => {
            dispatch({ type: 'moveRule', from: index, to: index + 1 });
          }}
        >
          ↓
        </button>
        <button
          type="button"
          aria-label={`Remove ${name}`}
          onClick={() => {
            dispatch({ type: 'removeRule', index });
          }}
        >
          ✕
        </button>
      </div>
      <div className="rule-conditions">
        <label className="rule-field">
          HoF{' '}
          <select
            value={rule.hof_tier ?? ''}
            onChange={(event) => {
              const value = event.target.value;
              update({ hof_tier: value === '' ? null : (value as HofTier) });
            }}
          >
            <option value="">any</option>
            {(Object.keys(HOF_LABELS) as HofTier[]).map((tier) => (
              <option key={tier} value={tier}>
                {HOF_LABELS[tier]}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="rule-statuses">
          <legend>Status (none = any)</legend>
          {STATUSES.map((status) => (
            <label key={status}>
              <input
                type="checkbox"
                checked={statuses.includes(status)}
                onChange={() => {
                  const next = statuses.includes(status)
                    ? statuses.filter((s) => s !== status)
                    : STATUSES.filter((s) => s === status || statuses.includes(s));
                  update({ status: next.length === 0 ? null : next });
                }}
              />
              {STATUS_LABELS[status]}
            </label>
          ))}
        </fieldset>
        <TriState
          label="Unreleased"
          value={rule.unreleased}
          onChange={(value) => {
            update({ unreleased: value });
          }}
        />
        <TriState
          label="Pinned"
          value={rule.pinned}
          onChange={(value) => {
            update({ pinned: value });
          }}
        />
      </div>
    </li>
  );
}

function GroupRules({
  rules,
  dispatch,
}: {
  rules: readonly GroupRule[];
  dispatch: Dispatch<DraftAction>;
}) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const keys = rules.map((rule) => rule.key);
  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (over) {
      dispatch({
        type: 'moveRule',
        from: keys.indexOf(String(active.id)),
        to: keys.indexOf(String(over.id)),
      });
    }
  };
  return (
    <section className="editor-section" aria-label="Groups">
      <h3>Groups</h3>
      <p className="muted hint">
        An item goes to the first group it matches; the rest go to Other.
      </p>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={keys} strategy={verticalListSortingStrategy}>
          <ol className="rule-list">
            {rules.map((rule, index) => (
              <RuleRow
                key={rule.key}
                rule={rule}
                index={index}
                count={rules.length}
                dispatch={dispatch}
              />
            ))}
          </ol>
        </SortableContext>
      </DndContext>
      <button
        type="button"
        onClick={() => {
          dispatch({ type: 'addRule' });
        }}
      >
        Add group
      </button>
    </section>
  );
}

function SortKeys({ draft, dispatch }: { draft: PolicyDraft; dispatch: Dispatch<DraftAction> }) {
  const keys = draft.config.sort;
  return (
    <section className="editor-section" aria-label="Sort keys">
      <h3>Sort within groups</h3>
      <ol className="sort-keys">
        {keys.map((key, index) => {
          const name = SORT_FIELD_LABELS[key.key];
          return (
            <li key={key.key} className="sort-key">
              <select
                aria-label={`Sort key ${String(index + 1)}`}
                value={key.key}
                onChange={(event) => {
                  dispatch({
                    type: 'updateSortKey',
                    index,
                    patch: { key: event.target.value as SortField },
                  });
                }}
              >
                {SORT_FIELDS.filter(
                  (field) => field === key.key || !keys.some((k) => k.key === field),
                ).map((field) => (
                  <option key={field} value={field}>
                    {SORT_FIELD_LABELS[field]}
                  </option>
                ))}
              </select>
              <select
                aria-label={`${name} direction`}
                value={key.descending ? 'desc' : 'asc'}
                onChange={(event) => {
                  dispatch({
                    type: 'updateSortKey',
                    index,
                    patch: { descending: event.target.value === 'desc' },
                  });
                }}
              >
                <option value="asc">ascending</option>
                <option value="desc">descending</option>
              </select>
              <button
                type="button"
                aria-label={`Move ${name} up`}
                disabled={index === 0}
                onClick={() => {
                  dispatch({ type: 'moveSortKey', from: index, to: index - 1 });
                }}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`Remove ${name}`}
                onClick={() => {
                  dispatch({ type: 'removeSortKey', index });
                }}
              >
                ✕
              </button>
            </li>
          );
        })}
      </ol>
      <button
        type="button"
        disabled={keys.length >= SORT_FIELDS.length}
        onClick={() => {
          dispatch({ type: 'addSortKey' });
        }}
      >
        Add sort key
      </button>
      <p className="muted hint">Ties: title, then release year. Missing values go last.</p>
    </section>
  );
}

function Weights({ draft, dispatch }: { draft: PolicyDraft; dispatch: Dispatch<DraftAction> }) {
  const { weights } = draft.config;
  return (
    <section className="editor-section" aria-label="Score weights">
      <h3>Score weights</h3>
      {WEIGHT_SLIDERS.map((slider) => (
        <label key={slider.key} className="weight">
          <span>{slider.label}</span>
          <input
            type="range"
            min={slider.min}
            max={Math.max(slider.max, weights[slider.key])}
            step={slider.step}
            value={weights[slider.key]}
            onChange={(event) => {
              dispatch({ type: 'setWeight', key: slider.key, value: Number(event.target.value) });
            }}
          />
          <output>{formatNumber(weights[slider.key])}</output>
        </label>
      ))}
    </section>
  );
}

/**
 * The quality / enjoyment slider (round 4, S30 notes): how much quality weighs in the RATING
 * sort key (Finished and Dropped in Library order; 0.5 = equal). Part of the draft, saved with
 * the policy. Shown only when a sort key of the draft is the rating.
 */
function RatingShare({ draft, dispatch }: { draft: PolicyDraft; dispatch: Dispatch<DraftAction> }) {
  if (!usesRating(draft.config)) {
    return null;
  }
  const percent = Math.round((draft.config.quality_share ?? 0.5) * 100);
  return (
    <section className="editor-section" aria-label="Rating">
      <h3>Rating</h3>
      <label className="quality-share" title="How Finished and Dropped are ranked by rating">
        <span>Enjoyment</span>
        <input
          type="range"
          aria-label="Quality share of the rating"
          min={0}
          max={100}
          step={5}
          value={percent}
          onChange={(event) => {
            dispatch({ type: 'setQualityShare', value: Number(event.target.value) / 100 });
          }}
        />
        <span>Quality</span>
        <output data-testid="quality-share">
          {percent === 50 ? 'equal' : `${String(percent)} % quality`}
        </output>
      </label>
    </section>
  );
}

function Preview({ draft, item }: { draft: PolicyDraft; item: LibraryItem | null }) {
  if (item === null) {
    return (
      <section className="editor-section" aria-label="Preview">
        <h3>Preview</h3>
        <p className="muted hint">
          Tick a row in the table to preview its score with these settings (backlog rows first, then
          the most recently ticked).
        </p>
      </section>
    );
  }
  const b = previewBreakdown(item.breakdown, draft.config.weights);
  return (
    <section className="editor-section" aria-label="Preview">
      <h3>Preview: {item.title}</h3>
      <table className="breakdown">
        <tbody>
          <tr>
            <th scope="row">Length</th>
            <td>
              {formatNumber(b.est_hours)} h{b.length_estimated && ' (median, ?)'}
            </td>
            <td>{formatNumber(b.length_term)}</td>
          </tr>
          <tr>
            <th scope="row">Priority</th>
            <td>
              {b.priority}
              {b.priority_estimated && ' (not set)'}
            </td>
            <td>{formatNumber(b.priority_term)}</td>
          </tr>
          <tr>
            <th scope="row">Owned</th>
            <td>{b.owned ? 'yes' : 'no'}</td>
            <td>{b.owned_term === 0 ? '0' : `−${formatNumber(b.owned_term)}`}</td>
          </tr>
          <tr className="breakdown-total">
            <th scope="row">Score</th>
            <td className="muted">now {formatNumber(item.breakdown.total)}</td>
            <td>{formatNumber(b.total)}</td>
          </tr>
          <tr>
            <th scope="row">Group</th>
            <td colSpan={2}>{groupLabelFor(item, draft.config.groups)}</td>
          </tr>
        </tbody>
      </table>
    </section>
  );
}

/** The form for one saved policy; remounted (by key) when another policy is picked. */
function PolicyForm({
  policy,
  medium,
  selectedItem,
  onUsePolicy,
  onDeleted,
}: {
  policy: PolicyOut;
  medium: Medium;
  selectedItem: LibraryItem | null;
  onUsePolicy: (policyId: string) => void;
  onDeleted: () => void;
}) {
  const [draft, dispatch] = useReducer(draftReducer, policy, draftFromPolicy);
  const [saveAsName, setSaveAsName] = useState<string | null>(null);
  const task = useApiTask([POLICIES_KEY, POLICY_DEFAULTS_KEY, LIBRARY_KEY]);
  // Deleting a policy resets the VIEWS that used it to their scope default, so they refetch too.
  const removal = useApiTask([POLICIES_KEY, POLICY_DEFAULTS_KEY, LIBRARY_KEY, VIEWS_PREFIX]);
  const dirty = isDirty(draft, policy);
  const problems = draftProblems(draft);
  const isDefault = policy.default_for.includes(medium);
  const body = { name: draft.name.trim(), config: draft.config };

  const save = () => {
    task.mutate(() =>
      apiRequest('patch', '/api/sort-policies/{policy_id}', {
        params: { policy_id: policy.id },
        body,
      }),
    );
  };
  const saveAs = (name: string) => {
    task.mutate(() => apiRequest('post', '/api/sort-policies', { body: { ...body, name } }), {
      onSuccess: (created) => {
        setSaveAsName(null);
        onUsePolicy((created as PolicyOut).id);
      },
    });
  };
  const remove = () => {
    if (!window.confirm(`Delete the sort policy “${policy.name}”?`)) {
      return;
    }
    removal.mutate(
      () =>
        apiRequest('delete', '/api/sort-policies/{policy_id}', {
          params: { policy_id: policy.id },
        }),
      { onSuccess: onDeleted },
    );
  };
  const setDefault = () => {
    task.mutate(() =>
      apiRequest('put', '/api/sort-policies/defaults/{scope}', {
        params: { scope: medium },
        body: { policy_id: policy.id },
      }),
    );
  };

  return (
    <>
      <label className="policy-name">
        Name{' '}
        <input
          value={draft.name}
          onChange={(event) => {
            dispatch({ type: 'rename', name: event.target.value });
          }}
        />
      </label>
      <GroupRules rules={draft.config.groups} dispatch={dispatch} />
      <SortKeys draft={draft} dispatch={dispatch} />
      <Weights draft={draft} dispatch={dispatch} />
      <RatingShare draft={draft} dispatch={dispatch} />
      <Preview draft={draft} item={selectedItem} />
      {problems.length > 0 && (
        <ul className="error problems">
          {problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      )}
      {task.error && (
        <p role="alert" className="error">
          Could not save: {task.error.message}
        </p>
      )}
      {removal.error && (
        <p role="alert" className="error">
          Could not delete: {removal.error.message}
        </p>
      )}
      <div className="form-actions editor-actions">
        <button
          type="button"
          disabled={!dirty || problems.length > 0 || task.isPending}
          onClick={save}
        >
          Save
        </button>
        <button
          type="button"
          disabled={!dirty || task.isPending}
          onClick={() => {
            dispatch({ type: 'load', draft: draftFromPolicy(policy) });
          }}
        >
          Discard
        </button>
        <button
          type="button"
          disabled={problems.length > 0 || task.isPending}
          onClick={() => {
            setSaveAsName(`${draft.name} (copy)`);
          }}
        >
          Save as…
        </button>
        <button
          type="button"
          disabled={dirty || isDefault || task.isPending}
          title={dirty ? 'Save the changes first' : undefined}
          onClick={setDefault}
        >
          {isDefault
            ? `Default for ${ITEM_NOUN[medium][1]}`
            : `Set as the ${ITEM_NOUN[medium][1]} default`}
        </button>
        <button
          type="button"
          className="danger"
          disabled={task.isPending || removal.isPending}
          onClick={remove}
        >
          Delete…
        </button>
      </div>
      {saveAsName !== null && (
        <form
          className="save-as"
          aria-label="Save policy as"
          onSubmit={(event) => {
            event.preventDefault();
            if (saveAsName.trim() !== '') {
              saveAs(saveAsName.trim());
            }
          }}
        >
          <label>
            New policy name{' '}
            <input
              value={saveAsName}
              onChange={(event) => {
                setSaveAsName(event.target.value);
              }}
            />
          </label>
          <div className="form-actions">
            <button type="submit" disabled={saveAsName.trim() === '' || task.isPending}>
              Save
            </button>
            <button
              type="button"
              onClick={() => {
                setSaveAsName(null);
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
    </>
  );
}

/**
 * The SORT POLICY editor. Picking a policy sorts the table with it at once; edits are previewed
 * on the selected row and apply to the table once saved.
 */
export function PolicyEditor({
  medium,
  policies,
  activePolicyId,
  selectedItem,
  onUsePolicy,
  onDeleted,
  onClose,
}: {
  medium: Medium;
  policies: readonly PolicyOut[];
  activePolicyId: string | null;
  selectedItem: LibraryItem | null;
  onUsePolicy: (policyId: string) => void;
  /** The shown policy was deleted: the table goes back to its default policy. */
  onDeleted: () => void;
  onClose: () => void;
}) {
  const policy = policies.find((p) => p.id === activePolicyId) ?? policies[0];
  return (
    <aside className="policy-editor" aria-label="Sort policy editor">
      <div className="editor-header">
        <h2>Sort policy</h2>
        <button type="button" aria-label="Close the sort policy editor" onClick={onClose}>
          ✕
        </button>
      </div>
      {policy === undefined ? (
        <p className="muted">
          No saved policies yet: run `uv run mediary seed` to add the defaults.
        </p>
      ) : (
        <>
          <label className="policy-pick">
            Policy{' '}
            <select
              value={policy.id}
              onChange={(event) => {
                onUsePolicy(event.target.value);
              }}
            >
              {policies.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <PolicyForm
            key={policy.id}
            policy={policy}
            medium={medium}
            selectedItem={selectedItem}
            onUsePolicy={onUsePolicy}
            onDeleted={onDeleted}
          />
        </>
      )}
    </aside>
  );
}
