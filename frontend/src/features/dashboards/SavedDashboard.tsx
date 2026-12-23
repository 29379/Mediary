import { useState } from 'react';

import type {
  Medium,
  PeriodMode,
  PlatformOut,
  SavedDashboard,
  WidgetConfig,
} from '../../shared/api/client.ts';
import { InlineRename } from '../../shared/ui/InlineRename.tsx';
import { useIsPhone } from '../../shared/ui/useMediaQuery.ts';
import { MediumSelect, mediumLabel } from '../library/index.ts';
import type { DashboardScope } from './dashboardsApi.ts';
import { PeriodControls } from './PeriodControls.tsx';
import { usePeriodChoices } from './periodChoices.ts';
import {
  KIND_LABELS,
  WIDGET_KINDS,
  dashboardMedia,
  draftToConfig,
  emptyDraft,
  moveWidget,
  platformsFor,
  removeWidget,
  uniqueName,
  widgetHeading,
  withMedium,
  type WidgetDraft,
} from './savedDashboards.ts';
import { useDeleteDashboard, useSaveDashboard } from './savedDashboardsApi.ts';
import {
  CountsWidget,
  DistributionsWidget,
  HallOfFameWidget,
  ScatterWidget,
  TopByYearWidget,
  type WidgetProps,
} from './Widgets.tsx';

const WIDGET_COMPONENTS = {
  counts: CountsWidget,
  distributions: DistributionsWidget,
  scatter: ScatterWidget,
  'hall-of-fame': HallOfFameWidget,
  'top-by-year': TopByYearWidget,
} satisfies Record<WidgetConfig['kind'], (props: WidgetProps) => React.JSX.Element>;

function platformName(platforms: readonly PlatformOut[], id: string | null | undefined) {
  return id ? (platforms.find((p) => p.id === id)?.name ?? null) : null;
}

/** One saved widget over the dashboard's period scope. */
function SavedWidget({
  config,
  mode,
  period,
  platforms,
}: {
  config: WidgetConfig;
  mode: PeriodMode;
  period: string | null;
  platforms: readonly PlatformOut[];
}) {
  const scope: DashboardScope = {
    medium: config.medium,
    mode,
    period,
    platformId: config.platform_id ?? null,
  };
  const Component = WIDGET_COMPONENTS[config.kind];
  const title = widgetHeading(
    config,
    mode,
    mediumLabel(config.medium),
    platformName(platforms, config.platform_id),
  );
  return <Component scope={scope} title={title} wide={config.width === 'full'} />;
}

/** The add-a-widget form: kind → MEDIUM → optional PLATFORM → title → width. */
function AddWidgetForm({
  platforms,
  medium,
  onAdd,
}: {
  platforms: readonly PlatformOut[];
  medium: Medium;
  onAdd: (config: WidgetConfig) => void;
}) {
  const [draft, setDraft] = useState<WidgetDraft>(() => emptyDraft(medium));
  const choices = platformsFor(platforms, draft.medium);
  return (
    <form
      className="dash-add-widget"
      aria-label="Add a widget"
      onSubmit={(event) => {
        event.preventDefault();
        onAdd(draftToConfig(draft));
        setDraft({ ...draft, title: '' });
      }}
    >
      <select
        aria-label="Widget kind"
        value={draft.kind}
        onChange={(event) => {
          setDraft({ ...draft, kind: event.target.value as WidgetDraft['kind'] });
        }}
      >
        {WIDGET_KINDS.map((kind) => (
          <option key={kind} value={kind}>
            {KIND_LABELS[kind]}
          </option>
        ))}
      </select>
      <MediumSelect
        label="Widget medium"
        value={draft.medium}
        onChange={(next) => {
          setDraft(withMedium(draft, next, platforms));
        }}
      />
      <select
        aria-label="Widget platform"
        value={draft.platformId}
        onChange={(event) => {
          setDraft({ ...draft, platformId: event.target.value });
        }}
      >
        <option value="">Any platform</option>
        {choices.map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
      <input
        aria-label="Widget title"
        placeholder="Title (optional)"
        maxLength={80}
        value={draft.title}
        onChange={(event) => {
          setDraft({ ...draft, title: event.target.value });
        }}
      />
      <select
        aria-label="Widget width"
        value={draft.width}
        onChange={(event) => {
          setDraft({ ...draft, width: event.target.value as WidgetDraft['width'] });
        }}
      >
        <option value="half">Half width</option>
        <option value="full">Full width</option>
      </select>
      <button type="submit">Add widget</button>
    </form>
  );
}

/** The editable list of a draft's widgets: move up / down, remove. */
function WidgetList({
  widgets,
  platforms,
  onChange,
}: {
  widgets: readonly WidgetConfig[];
  platforms: readonly PlatformOut[];
  onChange: (widgets: WidgetConfig[]) => void;
}) {
  if (widgets.length === 0) {
    return <p className="muted">No widgets yet. Add one below.</p>;
  }
  return (
    <ol className="dash-widget-list" aria-label="Widgets">
      {widgets.map((w, index) => {
        const label = widgetHeading(
          w,
          'played',
          mediumLabel(w.medium),
          platformName(platforms, w.platform_id),
        );
        return (
          <li key={index}>
            <span>
              {label} <span className="muted">({w.width})</span>
            </span>
            <button
              type="button"
              aria-label={`Move ${label} up`}
              disabled={index === 0}
              onClick={() => {
                onChange(moveWidget(widgets, index, -1));
              }}
            >
              ↑
            </button>
            <button
              type="button"
              aria-label={`Move ${label} down`}
              disabled={index === widgets.length - 1}
              onClick={() => {
                onChange(moveWidget(widgets, index, 1));
              }}
            >
              ↓
            </button>
            <button
              type="button"
              className="danger"
              aria-label={`Remove ${label}`}
              onClick={() => {
                onChange(removeWidget(widgets, index));
              }}
            >
              Remove
            </button>
          </li>
        );
      })}
    </ol>
  );
}

/** A named dashboard: one period picker for all its widgets, then the widgets in order.
 * Desktop has an edit mode; the phone only views (stage 39). */
export function SavedDashboardView({
  dashboard,
  all,
  platforms,
  medium,
  onSelect,
}: {
  dashboard: SavedDashboard;
  all: readonly SavedDashboard[];
  platforms: readonly PlatformOut[];
  /** The remembered MEDIUM, the add form's start. */
  medium: Medium;
  onSelect: (id: string) => void;
}) {
  const isPhone = useIsPhone();
  const [mode, setMode] = useState<PeriodMode>('played');
  const [period, setPeriod] = useState<string | null>(null);
  const [draft, setDraft] = useState<WidgetConfig[] | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const save = useSaveDashboard();
  const remove = useDeleteDashboard();
  const editing = draft !== null && !isPhone;
  const widgets = editing ? draft : dashboard.widgets;
  const media = dashboardMedia(dashboard.widgets);
  const choices = usePeriodChoices(media, mode);
  const names = all.map((d) => d.name);

  return (
    <>
      <div className="dash-filters">
        <PeriodControls
          medium={media[0] ?? medium}
          mode={mode}
          period={period}
          choices={choices}
          onMode={(next) => {
            setMode(next);
            setPeriod(null);
          }}
          onPeriod={setPeriod}
        />
        {!isPhone && !editing && (
          <>
            <button
              type="button"
              onClick={() => {
                setDraft([...dashboard.widgets]);
              }}
            >
              Edit
            </button>
            <InlineRename
              name={dashboard.name}
              label="Dashboard name"
              onRename={(name) => {
                save.mutate({ id: dashboard.id, body: { name, widgets: dashboard.widgets } });
              }}
            />
            {confirmDelete ? (
              <>
                <button
                  type="button"
                  className="danger"
                  onClick={() => {
                    remove.mutate(dashboard.id);
                  }}
                >
                  Really delete “{dashboard.name}”
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setConfirmDelete(false);
                  }}
                >
                  Cancel
                </button>
              </>
            ) : (
              <button
                type="button"
                className="danger"
                onClick={() => {
                  setConfirmDelete(true);
                }}
              >
                Delete
              </button>
            )}
          </>
        )}
      </div>
      {(save.isError || remove.isError) && (
        <p role="alert" className="error">
          {(save.error ?? remove.error)?.message}
        </p>
      )}
      {editing && (
        <section className="dash-editor" aria-label="Edit dashboard">
          <WidgetList widgets={draft} platforms={platforms} onChange={setDraft} />
          <AddWidgetForm
            platforms={platforms}
            medium={medium}
            onAdd={(config) => {
              setDraft([...draft, config]);
            }}
          />
          <div className="dash-editor-actions">
            <button
              type="button"
              className="primary"
              onClick={() => {
                save.mutate(
                  { id: dashboard.id, body: { name: dashboard.name, widgets: draft } },
                  {
                    onSuccess: () => {
                      setDraft(null);
                    },
                  },
                );
              }}
            >
              Save
            </button>
            <button
              type="button"
              onClick={() => {
                const name = uniqueName(`${dashboard.name} copy`, names);
                save.mutate(
                  { id: null, body: { name, widgets: draft } },
                  {
                    onSuccess: (made) => {
                      setDraft(null);
                      onSelect(made.id);
                    },
                  },
                );
              }}
            >
              Save as new
            </button>
            <button
              type="button"
              onClick={() => {
                setDraft(null);
              }}
            >
              Cancel
            </button>
          </div>
        </section>
      )}
      {widgets.length === 0 && !editing && (
        <p className="muted">This dashboard has no widgets yet. Use Edit to add some.</p>
      )}
      <div className={isPhone ? 'dash-grid dash-stack' : 'dash-grid'}>
        {widgets.map((config, index) => (
          <SavedWidget
            key={`${String(index)}-${config.kind}-${config.medium}`}
            config={isPhone ? { ...config, width: 'full' } : config}
            mode={mode}
            period={period}
            platforms={platforms}
          />
        ))}
      </div>
    </>
  );
}
