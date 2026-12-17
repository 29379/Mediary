import type { CandidateOut } from '../../shared/api/client.ts';
import { useCandidates } from './coversApi.ts';

function size(candidate: CandidateOut): string | null {
  return candidate.width !== null && candidate.height !== null
    ? `${String(candidate.width)} × ${String(candidate.height)}`
    : null;
}

/**
 * "Choose another": every COVER CANDIDATE from the medium's sources. Images load straight from
 * the source's CDN, without a referrer.
 */
export function CandidateGrid({
  entryId,
  busy,
  onChoose,
}: {
  entryId: string;
  busy: boolean;
  onChoose: (url: string) => void;
}) {
  const candidates = useCandidates(entryId);
  if (candidates.isPending) {
    return <p className="muted">Looking for candidates…</p>;
  }
  if (candidates.isError) {
    return (
      <p role="alert" className="error">
        Couldn't list the candidates: {candidates.error.message}
      </p>
    );
  }
  const { candidates: list, warnings } = candidates.data;
  return (
    <div className="candidates">
      {warnings.map((warning) => (
        <p key={warning} className="hint muted">
          {warning}
        </p>
      ))}
      {list.length === 0 ? (
        <p className="muted">
          No candidates. An entry needs a Steam, RAWG or Wikidata ID first (run the enrichment).
        </p>
      ) : (
        <ul className="candidate-grid" aria-label="Cover candidates">
          {list.map((candidate) => (
            <li key={candidate.url} className="candidate">
              <img
                src={candidate.url}
                alt={`${candidate.source} ${candidate.kind}`}
                loading="lazy"
                referrerPolicy="no-referrer"
              />
              <span className="candidate-meta muted">
                {[candidate.source, candidate.kind, size(candidate)].filter(Boolean).join(' · ')}
              </span>
              <span className="candidate-flags">
                {candidate.tried && <span className="flag">tried</span>}
                {candidate.rejected && <span className="flag danger">rejected</span>}
              </span>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  onChoose(candidate.url);
                }}
              >
                Use this
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
