import { Link } from 'react-router';

import { ImportPanel } from './ImportPanel.tsx';
import { useSideDatasets } from './sideApi.ts';
import './side-datasets.css';

/** `/side-datasets`: every SIDE DATASET; with none yet, the boss import. */
export function SideDatasetsPage() {
  const list = useSideDatasets();
  return (
    <div className="page side-page">
      <h1>Side datasets</h1>
      {list.isPending && <p className="muted">Loading…</p>}
      {list.error && (
        <p role="alert" className="error">
          Couldn't load the datasets: {list.error.message}
        </p>
      )}
      {list.data && list.data.length > 0 && (
        <ul className="side-list">
          {list.data.map((dataset) => (
            <li key={dataset.id}>
              <Link to={`/side-datasets/${dataset.id}`}>{dataset.name}</Link>
              <span className="muted">
                {' '}
                · {dataset.subjects} subjects · {dataset.items} items
              </span>
            </li>
          ))}
        </ul>
      )}
      {list.data?.length === 0 && (
        <>
          <p className="muted">No side datasets yet.</p>
          <ImportPanel datasetId={null} />
        </>
      )}
    </div>
  );
}
