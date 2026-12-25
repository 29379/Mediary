import { useEffect, useMemo, useState } from 'react';
import { Link, Navigate, NavLink, useParams, useSearchParams } from 'react-router';

import {
  apiRequest,
  type LibraryItem,
  type Medium,
  type ViewOut,
} from '../../shared/api/client.ts';
import { readCurrentMedium, rememberMedium } from '../../shared/ui/currentMedium.ts';
import { useHistoryValue } from '../../shared/ui/useHistoryValue.ts';
import { useIsPhone } from '../../shared/ui/useMediaQuery.ts';
import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { BulkBar, RefetchToast } from './BulkActions.tsx';
import { useBulkRefetch } from './bulkRefetch.ts';
import { ColumnPicker } from './ColumnPicker.tsx';
import { countLabel } from './format.ts';
import { LAYOUT_KEY, LAYOUTS, type Layout } from './layout.ts';
import { useApiTask, usePolicies, useRowActions, useViews, viewsKey } from './libraryApi.ts';
import { LibraryView } from './LibraryView.tsx';
import { ENABLED_MEDIA, ITEM_NOUN, MEDIUM_CHIPS, enabledMedium } from './media.ts';
import { usePeriodFilter, type PeriodFilter } from './periodFilter.ts';
import { PolicyEditor } from './PolicyEditor.tsx';
import { filterGroups } from './librarySearch.ts';
import { previewItem } from './policyEditor.ts';
import { holdingActions, useDeferredOrder } from './useDeferredOrder.ts';
import { useLibrary } from './useLibrary.ts';
import { ViewSwitcher } from './ViewSwitcher.tsx';
import { renamedViewBody, useWorkingView, viewBody } from './workingView.ts';
import './library.css';

function MediumChips() {
  return (
    <nav aria-label="Medium" className="chips">
      {MEDIUM_CHIPS.map((chip) =>
        chip.enabled ? (
          <NavLink key={chip.key} to={`/library/${chip.key}`} className="chip">
            {chip.label}
          </NavLink>
        ) : (
          <span
            key={chip.key}
            className="chip chip-disabled"
            aria-disabled="true"
            title="Arrives in a later stage"
          >
            {chip.label}
          </span>
        ),
      )}
    </nav>
  );
}

const LAYOUT_LABELS: Record<Layout, string> = { table: 'Table', grid: 'Grid' };

function LayoutToggle({
  layout,
  onChange,
}: {
  layout: Layout;
  onChange: (layout: Layout) => void;
}) {
  return (
    <div role="group" aria-label="Layout" className="segmented">
      {LAYOUTS.map((value) => (
        <button
          key={value}
          type="button"
          aria-pressed={layout === value}
          onClick={() => {
            onChange(value);
          }}
        >
          {LAYOUT_LABELS[value]}
        </button>
      ))}
    </div>
  );
}

/** All periods or one PERIOD (ADR-0022); the Backlog is shown either way. */
function PeriodSelect({ filter }: { filter: PeriodFilter }) {
  return (
    <select
      className="library-period"
      aria-label="Period"
      title="Show the entries played in one period; the Backlog is always shown"
      value={filter.period ?? ''}
      onChange={(event) => {
        filter.choose(event.target.value === '' ? null : event.target.value);
      }}
    >
      <option value="">All periods</option>
      {filter.periods.map((period) => (
        <option key={period.id} value={period.id}>
          {period.name}
        </option>
      ))}
    </select>
  );
}

function findItem(groups: readonly { items: readonly LibraryItem[] }[], id: string | null) {
  if (id === null) {
    return null;
  }
  for (const group of groups) {
    const item = group.items.find((candidate) => candidate.entry_id === id);
    if (item) {
      return item;
    }
  }
  return null;
}

export function LibraryPage() {
  const { medium: param } = useParams();
  const medium = enabledMedium(param);
  if (medium === null) {
    // `/library` (or an unknown MEDIUM) opens the MEDIUM the user last worked with.
    return <Navigate to={`/library/${readCurrentMedium(ENABLED_MEDIA)}`} replace />;
  }
  return <MediumLibrary key={medium} medium={medium} />;
}

function MediumLibrary({ medium }: { medium: Medium }) {
  const isPhone = useIsPhone();
  useEffect(() => rememberMedium(medium), [medium]);
  const [searchParams, setSearchParams] = useSearchParams();
  const viewId = searchParams.get('view');
  const [storedLayout, setStoredLayout] = useStoredState<Layout>(LAYOUT_KEY, 'table', LAYOUTS);
  const views = useViews(medium);
  const policies = usePolicies();
  const view: ViewOut | null = views.data?.find((v) => v.id === viewId) ?? null;
  const { working, dirty, change, discard } = useWorkingView(view, medium, storedLayout);
  const periodFilter = usePeriodFilter();
  const period = periodFilter.period;
  const library = useLibrary(
    {
      medium,
      view: view?.id,
      policy: working.policyId ?? undefined,
      period: period ?? undefined,
    },
    period !== undefined,
  );
  const rows = useRowActions();
  // Edited rows hold their place until Re-sort; another VIEW or policy re-sorts (stage 30).
  const deferred = useDeferredOrder(
    library.data,
    `${view?.id ?? ''}|${working.policyId ?? ''}|${period ?? ''}`,
  );
  const display = deferred.shown?.library;
  const actions = holdingActions(rows.actions, deferred.hold);
  const viewTask = useApiTask([viewsKey(medium)]);
  const [editorOpen, setEditorOpen] = useState(false);
  // Ticked rows in tick order: the bulk actions use them, and the policy preview picks one.
  const [tickOrder, setTickOrder] = useState<readonly string[]>([]);
  const checked = useMemo(() => new Set(tickOrder), [tickOrder]);
  const [query, setQuery] = useHistoryValue('library.search');
  const shown = useMemo(
    () => display && { ...display, groups: filterGroups(display.groups, query) },
    [display, query],
  );
  const searchOpen = useMemo(
    () => (query.trim() && shown ? new Set(shown.groups.map((g) => g.key)) : undefined),
    [query, shown],
  );
  const refetch = useBulkRefetch();

  const selectView = (id: string | null) => {
    setSearchParams(id === null ? {} : { view: id });
  };
  const setLayout = (layout: Layout) => {
    if (view === null) {
      setStoredLayout(layout);
    } else {
      change({ layout });
    }
  };
  const saveView = () => {
    if (view !== null) {
      viewTask.mutate(
        () =>
          apiRequest('put', '/api/views/{view_id}', {
            params: { view_id: view.id },
            body: viewBody(working, view.name, medium, view.filters),
          }),
        { onSuccess: discard },
      );
    }
  };
  const saveViewAs = (name: string) => {
    viewTask.mutate(
      () => apiRequest('post', '/api/views', { body: viewBody(working, name, medium) }),
      {
        onSuccess: (created) => {
          selectView((created as ViewOut).id);
        },
      },
    );
  };

  const renameView = (name: string) => {
    if (view !== null) {
      viewTask.mutate(() =>
        apiRequest('put', '/api/views/{view_id}', {
          params: { view_id: view.id },
          body: renamedViewBody(view, name),
        }),
      );
    }
  };
  const deleteView = () => {
    if (view !== null) {
      viewTask.mutate(
        () => apiRequest('delete', '/api/views/{view_id}', { params: { view_id: view.id } }),
        {
          onSuccess: () => {
            selectView(null);
          },
        },
      );
    }
  };

  const editing = !isPhone && working.layout === 'table';
  const selectedItem = display ? previewItem(display.groups, tickOrder) : null;
  const allIds = display?.groups.flatMap((g) => g.items.map((i) => i.entry_id)) ?? [];
  const toggleChecked = (entryId: string) => {
    setTickOrder((before) =>
      before.includes(entryId) ? before.filter((id) => id !== entryId) : [...before, entryId],
    );
  };
  const titleOf = (entryId: string) =>
    (library.data && findItem(library.data.groups, entryId)?.title) ?? entryId;
  const error = rows.error ?? viewTask.error;

  return (
    <section className={`page library-page${editorOpen ? ' with-editor' : ''}`}>
      <div className="library-main">
        <div className="library-toolbar">
          <MediumChips />
          <input
            type="search"
            className="library-search"
            aria-label="Search the library"
            placeholder="Search titles"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
            }}
          />
          <PeriodSelect filter={periodFilter} />
          <ViewSwitcher
            views={views.data ?? []}
            selected={view}
            dirty={dirty}
            busy={viewTask.isPending}
            onSelect={selectView}
            onSave={saveView}
            onSaveAs={saveViewAs}
            onDiscard={discard}
            onRename={renameView}
            onDelete={deleteView}
          />
          {editing && (
            <ColumnPicker
              medium={medium}
              columns={working.columns}
              onChange={(columns) => {
                change({ columns });
              }}
            />
          )}
          {editing && deferred.outOfPlace > 0 && (
            <span className="resort">
              <button
                type="button"
                className="resort-button primary"
                title="Put the edited rows where the sort policy puts them"
                onClick={deferred.resort}
              >
                Re-sort ({deferred.outOfPlace})
              </button>
              <span className="muted hint">
                {deferred.outOfPlace === 1 ? 'An edited row waits' : 'Edited rows wait'} in place
                (marked); Re-sort moves them
              </span>
            </span>
          )}
          {!isPhone && (
            <Link to="/quick-add" className="toolbar-link">
              ＋ Quick-add
            </Link>
          )}
          {!isPhone && (
            <button
              type="button"
              aria-pressed={editorOpen}
              onClick={() => {
                setEditorOpen((open) => !open);
              }}
            >
              Sort policy
            </button>
          )}
          <LayoutToggle layout={working.layout} onChange={setLayout} />
        </div>
        {error && (
          <p role="alert" className="error">
            Could not save the change: {error.message}{' '}
            <button
              type="button"
              onClick={() => {
                rows.reset();
                viewTask.reset();
              }}
            >
              Dismiss
            </button>
          </p>
        )}
        {library.isPending && <p className="muted">Loading the library…</p>}
        {library.isError && (
          <p role="alert" className="error">
            Could not load the library: {library.error.message}
          </p>
        )}
        {library.data && display && (
          <>
            <p className="library-summary muted">
              {countLabel(library.data.total, ITEM_NOUN[medium])} · sorted by{' '}
              {library.data.policy_name}
              {period && (
                <> · {periodFilter.periods.find((p) => p.id === period)?.name} and the Backlog</>
              )}
            </p>
            {editing && (
              <BulkBar
                count={checked.size}
                total={allIds.length}
                busy={refetch.running}
                onRefetch={() => {
                  refetch.start([...tickOrder]);
                  setTickOrder([]);
                }}
                onSelectAll={() => {
                  setTickOrder(allIds);
                }}
                onClear={() => {
                  setTickOrder([]);
                }}
              />
            )}
            {query.trim() && shown?.groups.length === 0 ? (
              <p className="muted">No titles match “{query.trim()}”.</p>
            ) : (
              <LibraryView
                library={shown ?? display}
                forceOpen={searchOpen}
                medium={medium}
                layout={working.layout}
                columns={working.columns}
                actions={editing ? actions : undefined}
                selection={{ selectedId: selectedItem?.entry_id ?? null }}
                checks={editing ? { checked, toggle: toggleChecked } : undefined}
                moved={deferred.shown?.moved}
              />
            )}
          </>
        )}
      </div>
      <RefetchToast refetch={refetch} titleOf={titleOf} />
      {editorOpen && !isPhone && (
        <PolicyEditor
          medium={medium}
          policies={policies.data ?? []}
          activePolicyId={working.policyId ?? library.data?.policy_id ?? null}
          selectedItem={selectedItem}
          onUsePolicy={(policyId) => {
            change({ policyId });
          }}
          onDeleted={() => {
            change({ policyId: null });
          }}
          onClose={() => {
            setEditorOpen(false);
          }}
        />
      )}
    </section>
  );
}
