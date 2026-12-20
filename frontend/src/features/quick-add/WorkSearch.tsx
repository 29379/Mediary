import { useState, type ReactNode } from 'react';
import { Link } from 'react-router';

import type { Medium, SearchHit } from '../../shared/api/client.ts';
import { useDebouncedValue } from '../../shared/ui/useDebouncedValue.ts';
import { COVER_RATIO } from '../library/index.ts';
import { MIN_QUERY, SEARCH_DEBOUNCE_MS, useSearch } from './quickAddApi.ts';
import { hitLabel } from './quickAddForm.ts';

function HitCard({
  hit,
  medium,
  children,
}: {
  hit: SearchHit;
  medium: Medium;
  children: ReactNode;
}) {
  return (
    <li className="hit">
      {hit.cover_url ? (
        <img
          src={hit.cover_url}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          style={{ aspectRatio: COVER_RATIO[medium] }}
        />
      ) : (
        <span className="hit-no-cover" style={{ aspectRatio: COVER_RATIO[medium] }} />
      )}
      <span className="hit-text">
        <strong>{hitLabel(hit)}</strong>
        {hit.polish_title && hit.polish_title !== hit.title && (
          <span className="muted">{hit.polish_title}</span>
        )}
        {hit.creators.length > 0 && <span className="muted">{hit.creators.join(', ')}</span>}
        <span className="muted hit-sources">
          {[hit.kind && hit.kind !== 'game' ? hit.kind : null, hit.sources.join(' · ')]
            .filter(Boolean)
            .join(' — ')}
        </span>
        {hit.entry_id && (
          <Link to={`/entries/${hit.entry_id}`} className="hit-owned">
            In your library
          </Link>
        )}
      </span>
      <span className="hit-action">{children}</span>
    </li>
  );
}

/**
 * A debounced search over the MEDIUM's SOURCES, one card per WORK. `action` renders each
 * card's button (pick for quick-add, use for IMPORT REVIEW).
 */
export function WorkSearch({
  medium,
  initialQuery = '',
  label = 'Search',
  action,
  footer,
}: {
  medium: Medium;
  initialQuery?: string;
  label?: string;
  action: (hit: SearchHit) => ReactNode;
  footer?: (query: string) => ReactNode;
}) {
  const [query, setQuery] = useState(initialQuery);
  const settled = useDebouncedValue(query, SEARCH_DEBOUNCE_MS);
  const search = useSearch(medium, settled);
  const typing = query.trim() !== settled.trim();
  const ready = settled.trim().length >= MIN_QUERY;

  return (
    <div className="work-search">
      <input
        type="search"
        aria-label={label}
        placeholder="Title…"
        value={query}
        autoFocus
        onChange={(event) => {
          setQuery(event.target.value);
        }}
      />
      {ready && (search.isFetching || typing) && <p className="muted">Searching…</p>}
      {search.isError && (
        <p role="alert" className="error">
          Search failed: {search.error.message}
        </p>
      )}
      {search.data?.warnings.map((warning) => (
        <p key={warning} className="hint muted">
          {warning}
        </p>
      ))}
      {search.data && !typing && (
        <>
          {search.data.hits.length === 0 ? (
            <p className="muted">No results for “{settled.trim()}”.</p>
          ) : (
            <ul className="hits" aria-label="Search results">
              {search.data.hits.map((hit) => (
                <HitCard key={`${hit.source}:${hit.source_id}`} hit={hit} medium={medium}>
                  {action(hit)}
                </HitCard>
              ))}
            </ul>
          )}
        </>
      )}
      {footer?.(query)}
    </div>
  );
}
