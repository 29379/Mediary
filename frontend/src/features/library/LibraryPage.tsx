import { Navigate, NavLink, useParams } from 'react-router';

import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { countLabel } from './format.ts';
import { LAYOUT_KEY, LAYOUTS, type Layout } from './layout.ts';
import { LibraryView } from './LibraryView.tsx';
import { ITEM_NOUN, MEDIUM_CHIPS, enabledMedium } from './media.ts';
import { useLibrary } from './useLibrary.ts';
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

export function LibraryPage() {
  const { medium: param } = useParams();
  const medium = enabledMedium(param);
  const [layout, setLayout] = useStoredState<Layout>(LAYOUT_KEY, 'table', LAYOUTS);
  const library = useLibrary({ medium: medium ?? 'game' });

  if (medium === null) {
    return <Navigate to="/library/game" replace />;
  }
  return (
    <section className="page library-page">
      <div className="library-toolbar">
        <MediumChips />
        <LayoutToggle layout={layout} onChange={setLayout} />
      </div>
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
          <LibraryView library={library.data} medium={medium} layout={layout} />
        </>
      )}
    </section>
  );
}
