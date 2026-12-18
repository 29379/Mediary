import { useEffect } from 'react';
import { Link, useLocation, useParams, useSearchParams } from 'react-router';

import { DataEditor } from './DataEditor.tsx';
import { PanelView } from './PanelView.tsx';
import { useSideDataset, useSideStats } from './sideApi.ts';
import './side-datasets.css';

type Tab = 'panel' | 'data';
const TABS: readonly { key: Tab; label: string }[] = [
  { key: 'panel', label: 'Panel' },
  { key: 'data', label: 'Data' },
];

/** `/side-datasets/:datasetId[?tab=data&subject=…&perspective=…]`: the panel and the data editor. */
export function SideDatasetPage() {
  const { datasetId = '' } = useParams();
  const [search, setSearch] = useSearchParams();
  const location = useLocation();
  const tab: Tab = search.get('tab') === 'data' ? 'data' : 'panel';
  const subjectId = search.get('subject');
  const perspective = search.get('perspective') ?? 'all';
  const dataset = useSideDataset(datasetId);
  const stats = useSideStats(datasetId);

  const update = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(search);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) {
        next.delete(key);
      } else {
        next.set(key, value);
      }
    }
    setSearch(next, { replace: true });
  };

  const statsReady = stats.data !== undefined;
  useEffect(() => {
    if (statsReady && location.hash === '#explorer') {
      document.getElementById('explorer')?.scrollIntoView?.();
    }
  }, [statsReady, location.hash]);

  return (
    <div className="page side-page">
      <nav className="side-back">
        <Link to="/side-datasets">← Side datasets</Link>
      </nav>
      <h1>{dataset.data?.name ?? 'Side dataset'}</h1>
      {dataset.error && (
        <p role="alert" className="error">
          Couldn't load the dataset: {dataset.error.message}
        </p>
      )}
      <div className="side-tabs" role="tablist" aria-label="Dataset sections">
        {TABS.map(({ key, label }) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => {
              update({ tab: key === 'panel' ? null : key });
            }}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === 'panel' && (
        <div role="tabpanel" aria-label="Panel">
          {stats.isPending && <p className="muted">Loading…</p>}
          {stats.error && (
            <p role="alert" className="error">
              Couldn't load the statistics: {stats.error.message}
            </p>
          )}
          {stats.data && (
            <PanelView
              datasetId={datasetId}
              stats={stats.data}
              subjectId={subjectId}
              perspective={perspective}
              onExplore={(subject, nextPerspective) => {
                update({
                  subject,
                  perspective: nextPerspective === 'all' ? null : nextPerspective,
                });
              }}
            />
          )}
        </div>
      )}
      {tab === 'data' && (
        <div role="tabpanel" aria-label="Data">
          {dataset.data && (
            <DataEditor
              dataset={dataset.data}
              subjectId={subjectId}
              onSubject={(subject) => {
                update({ subject });
              }}
            />
          )}
        </div>
      )}
    </div>
  );
}
