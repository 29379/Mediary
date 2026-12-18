import { Link } from 'react-router';

import { fmt } from './panelCharts.ts';
import { useSideItems, type LinkedSubject } from './sideApi.ts';
import './side-datasets.css';
import { summarise } from './summary.ts';

function SubjectCard({ dataset, subject }: LinkedSubject) {
  const items = useSideItems(dataset.id, subject.id);
  const summary = items.data ? summarise(items.data, dataset.parameters.min_valid_rating) : null;
  const panel = `/side-datasets/${dataset.id}?subject=${subject.id}#explorer`;
  return (
    <section className="side-summary" aria-label={`${dataset.name}: ${subject.label}`}>
      <h3>{dataset.name}</h3>
      {items.isPending && <p className="muted">Loading…</p>}
      {summary && (
        <dl>
          <div>
            <dt>Rated</dt>
            <dd>
              {summary.rated}
              {summary.unrated > 0 && (
                <span className="muted"> (+{summary.unrated} not rated)</span>
              )}
            </dd>
          </div>
          <div>
            <dt>Mean</dt>
            <dd>
              {fmt(summary.mean)} / {dataset.rating_max}
            </dd>
          </div>
          {summary.best.length > 0 && (
            <div>
              <dt>Best ({summary.best[0]?.rating})</dt>
              <dd>{summary.best.map((item) => item.name).join(', ')}</dd>
            </div>
          )}
          {summary.worst.length > 0 && (
            <div>
              <dt>Worst ({summary.worst[0]?.rating})</dt>
              <dd>{summary.worst.map((item) => item.name).join(', ')}</dd>
            </div>
          )}
        </dl>
      )}
      <Link to={panel}>Open in the panel →</Link>
    </section>
  );
}

export function SideDatasetCards({ linked }: { linked: readonly LinkedSubject[] }) {
  return (
    <div className="side-summaries">
      {linked.map((link) => (
        <SubjectCard key={link.subject.id} {...link} />
      ))}
    </div>
  );
}
