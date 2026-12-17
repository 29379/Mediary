import { useState } from 'react';
import { Link, Navigate, NavLink, useParams, useSearchParams } from 'react-router';

import {
  apiRequest,
  type LibraryItem,
  type Medium,
  type ViewOut,
} from '../../shared/api/client.ts';
import { useIsPhone } from '../../shared/ui/useMediaQuery.ts';
import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { BulkBar, RefetchToast } from './BulkActions.tsx';
import { useBulkRefetch } from './bulkRefetch.ts';
import { ColumnPicker } from './ColumnPicker.tsx';
import { countLabel } from './format.ts';
import { LAYOUT_KEY, LAYOUTS, type Layout } from './layout.ts';
import { useApiTask, usePolicies, useRowActions, useViews, viewsKey } from './libraryApi.ts';
import { LibraryView } from './LibraryView.tsx';
import { ITEM_NOUN, MEDIUM_CHIPS, enabledMedium } from './media.ts';
import { PolicyEditor } from './PolicyEditor.tsx';
import { useLibrary } from './useLibrary.ts';
import { ViewSwitcher } from './ViewSwitcher.tsx';
import { useWorkingView, viewBody } from './workingView.ts';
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
    return <Navigate to="/library/game" replace />;
  }
  return <MediumLibrary key={medium} medium={medium} />;
}

function MediumLibrary({ medium }: { medium: Medium }) {
  const isPhone = useIsPhone();
  const [searchParams, setSearchParams] = useSearchParams();
  const viewId = searchParams.get('view');
  const [storedLayout, setStoredLayout] = useStoredState<Layout>(LAYOUT_KEY, 'table', LAYOUTS);
  const views = useViews(medium);
  const policies = usePolicies();
  const view: ViewOut | null = views.data?.find((v) => v.id === viewId) ?? null;
  const { working, dirty, change, discard } = useWorkingView(view, medium, storedLayout);
  const library = useLibrary({
    medium,
    view: view?.id,
    policy: working.policyId ?? undefined,
  });
  const rows = useRowActions();
  const viewTask = useApiTask([viewsKey(medium)]);
  const [editorOpen, setEditorOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => new Set());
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

  const editing = !isPhone && working.layout === 'table';
  const selectedItem = library.data ? findItem(library.data.groups, selectedId) : null;
  const allIds = library.data?.groups.flatMap((g) => g.items.map((i) => i.entry_id)) ?? [];
  const toggleChecked = (entryId: string) => {
    setChecked((before) => {
      const next = new Set(before);
      if (!next.delete(entryId)) {
        next.add(entryId);
      }
      return next;
    });
  };
  const titleOf = (entryId: string) =>
    (library.data && findItem(library.data.groups, entryId)?.title) ?? entryId;
  const error = rows.error ?? viewTask.error;

  return (
    <section className={`page library-page${editorOpen ? ' with-editor' : ''}`}>
      <div className="library-main">
        <div className="library-toolbar">
          <MediumChips />
          <ViewSwitcher
            views={views.data ?? []}
            selected={view}
            dirty={dirty}
            busy={viewTask.isPending}
            onSelect={selectView}
            onSave={saveView}
            onSaveAs={saveViewAs}
            onDiscard={discard}
          />
          {editing && (
            <ColumnPicker
              columns={working.columns}
              onChange={(columns) => {
                change({ columns });
              }}
            />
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
        {library.data && (
          <>
            <p className="library-summary muted">
              {countLabel(library.data.total, ITEM_NOUN[medium])} · sorted by{' '}
              {library.data.policy_name}
            </p>
            {editing && (
              <BulkBar
                count={checked.size}
                total={allIds.length}
                busy={refetch.running}
                onRefetch={() => {
                  refetch.start([...checked]);
                  setChecked(new Set());
                }}
                onSelectAll={() => {
                  setChecked(new Set(allIds));
                }}
                onClear={() => {
                  setChecked(new Set());
                }}
              />
            )}
            <LibraryView
              library={library.data}
              medium={medium}
              layout={working.layout}
              columns={working.columns}
              actions={editing ? rows.actions : undefined}
              selection={{
                selectedId,
                onSelect: (item) => {
                  setSelectedId(item.entry_id);
                },
              }}
              checks={editing ? { checked, toggle: toggleChecked } : undefined}
            />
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
          onClose={() => {
            setEditorOpen(false);
          }}
        />
      )}
    </section>
  );
}
