// The Wanted page (stage 31, README §5): every want line, filterable by MEDIUM, PLATFORM, format
// and DRM-free, sorted by PRIORITY or title. Wanted hardware is listed apart. Stage 32: each
// want line and wanted hardware can go on the SHOPPING LIST.
import { useQuery } from '@tanstack/react-query';
import { useState, type ReactNode } from 'react';
import { Link } from 'react-router';

import {
  apiRequest,
  type CopyFormat,
  type Medium,
  type PlatformOut,
  type WantedOut,
  type WantedSort,
} from '../../shared/api/client.ts';
import { PLATFORMS_KEY, WANTED_KEY } from '../../shared/api/queryKeys.ts';
import { useStoredState } from '../../shared/ui/useStoredState.ts';
import { onTheList, useShopping, useShoppingWrite } from '../shopping/index.ts';
import {
  COVER_RATIO,
  EITHER,
  ENABLED_MEDIA,
  FORMAT_LABELS,
  NONE,
  mediumLabel,
} from '../library/index.ts';
import {
  DRM_LABELS,
  NO_FILTERS,
  SORT_LABELS,
  filterPlatforms,
  wantedHardware,
  wantedQuery,
  type DrmChoice,
  type WantedFilters,
} from './wantedFilters.ts';
import './wanted.css';

const SORTS: readonly WantedSort[] = ['priority', 'title'];
const DRM_CHOICES: readonly DrmChoice[] = ['any', 'drm_free', 'drm'];
const EMPTY_PLATFORMS: readonly PlatformOut[] = [];

function useWanted(filters: WantedFilters) {
  return useQuery({
    queryKey: [WANTED_KEY, filters],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/wanted', { query: wantedQuery(filters), signal }),
  });
}

function usePlatformList() {
  return useQuery({
    queryKey: [...PLATFORMS_KEY],
    queryFn: ({ signal }) => apiRequest('get', '/api/platforms', { signal }),
    staleTime: Infinity,
  });
}

/** "Add to shopping list", or a link to it once the line / hardware is on it. */
function ShoppingAction({
  label,
  listed,
  pending,
  onAdd,
}: {
  label: string;
  listed: boolean;
  pending: boolean;
  onAdd: () => void;
}) {
  if (listed) {
    return (
      <Link to="/shopping" className="muted">
        On the shopping list
      </Link>
    );
  }
  return (
    <button
      type="button"
      aria-label={`Add ${label} to the shopping list`}
      disabled={pending}
      onClick={onAdd}
    >
      ＋ Shopping list
    </button>
  );
}

function WantedRow({ row, action }: { row: WantedOut; action: ReactNode }) {
  return (
    <tr>
      <td className="col-cover">
        <img
          className="cover cover-thumb"
          src={row.cover.thumb}
          alt=""
          loading="lazy"
          decoding="async"
          style={{ aspectRatio: COVER_RATIO[row.medium] }}
        />
      </td>
      <td>
        <Link to={`/entries/${row.entry_id}`}>{row.title}</Link>
        {row.release_year !== null && <span className="muted"> ({row.release_year})</span>}
      </td>
      <td>{row.platform_name}</td>
      <td>{row.format ? FORMAT_LABELS[row.format] : EITHER}</td>
      <td>{row.drm_free ? 'DRM-free' : ''}</td>
      <td className="numeric">{row.priority ?? NONE}</td>
      <td>{action}</td>
    </tr>
  );
}

function Filters({
  filters,
  platforms,
  onChange,
}: {
  filters: WantedFilters;
  platforms: readonly PlatformOut[];
  onChange: (next: WantedFilters) => void;
}) {
  return (
    <div className="wanted-filters">
      <label>
        Medium
        <select
          value={filters.medium ?? ''}
          onChange={(event) => {
            onChange({ ...filters, medium: (event.target.value || null) as Medium | null });
          }}
        >
          <option value="">All</option>
          {ENABLED_MEDIA.map((medium) => (
            <option key={medium} value={medium}>
              {mediumLabel(medium)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Platform
        <select
          value={filters.platformId ?? ''}
          onChange={(event) => {
            onChange({ ...filters, platformId: event.target.value || null });
          }}
        >
          <option value="">All</option>
          {filterPlatforms(platforms).map((platform) => (
            <option key={platform.id} value={platform.id}>
              {platform.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Format
        <select
          value={filters.format ?? ''}
          onChange={(event) => {
            onChange({ ...filters, format: (event.target.value || null) as CopyFormat | null });
          }}
        >
          <option value="">Any</option>
          <option value="physical">{FORMAT_LABELS.physical}</option>
          <option value="digital">{FORMAT_LABELS.digital}</option>
        </select>
      </label>
      <label>
        DRM
        <select
          value={filters.drm}
          onChange={(event) => {
            onChange({ ...filters, drm: event.target.value as DrmChoice });
          }}
        >
          {DRM_CHOICES.map((choice) => (
            <option key={choice} value={choice}>
              {DRM_LABELS[choice]}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}

export function WantedPage() {
  const [sort, setSort] = useStoredState<WantedSort>('mediary.wanted.sort', 'priority', SORTS);
  const [filters, setFilters] = useState<Omit<WantedFilters, 'sort'>>(NO_FILTERS);
  const scope: WantedFilters = { ...filters, sort };
  const wanted = useWanted(scope);
  const platforms = usePlatformList().data ?? EMPTY_PLATFORMS;
  const hardware = wantedHardware(platforms);
  const listed = onTheList(useShopping().data);
  const shoppingWrite = useShoppingWrite();
  const addToList = (body: { want_line_id: string } | { platform_id: string }) => {
    shoppingWrite.mutate(() => apiRequest('post', '/api/shopping/items', { body }));
  };
  return (
    <section className="page wanted-page">
      <h1>Wanted</h1>
      <p>
        <Link to="/shopping">Shopping list →</Link>
      </p>
      {shoppingWrite.error && (
        <p role="alert" className="error">
          {shoppingWrite.error.message}
        </p>
      )}
      <div className="wanted-toolbar">
        <Filters
          filters={scope}
          platforms={platforms}
          onChange={({ sort: nextSort, ...rest }) => {
            setFilters(rest);
            setSort(nextSort);
          }}
        />
        <div role="radiogroup" aria-label="Sort by" className="wanted-sort">
          {SORTS.map((key) => (
            <button
              key={key}
              type="button"
              role="radio"
              aria-checked={sort === key}
              className={sort === key ? 'active' : undefined}
              onClick={() => {
                setSort(key);
              }}
            >
              {SORT_LABELS[key]}
            </button>
          ))}
        </div>
      </div>
      {wanted.isPending && <p className="muted">Loading…</p>}
      {wanted.isError && (
        <p role="alert" className="error">
          Couldn't load the wanted list: {wanted.error.message}
        </p>
      )}
      {wanted.data?.length === 0 && (
        <p className="muted">Nothing wanted here. Add want lines in an entry's Details tab.</p>
      )}
      {wanted.data && wanted.data.length > 0 && (
        <table className="wanted-table">
          <caption className="visually-hidden">Want lines</caption>
          <thead>
            <tr>
              <th scope="col">
                <span className="visually-hidden">Cover</span>
              </th>
              <th scope="col">Title</th>
              <th scope="col">Platform</th>
              <th scope="col">Format</th>
              <th scope="col">DRM-free</th>
              <th scope="col" className="numeric">
                Priority
              </th>
              <th scope="col">
                <span className="visually-hidden">Shopping list</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {wanted.data.map((row) => (
              <WantedRow
                key={row.line_id}
                row={row}
                action={
                  <ShoppingAction
                    label={`${row.title} (${row.platform_name})`}
                    listed={listed.lines.has(row.line_id)}
                    pending={shoppingWrite.isPending}
                    onAdd={() => {
                      addToList({ want_line_id: row.line_id });
                    }}
                  />
                }
              />
            ))}
          </tbody>
        </table>
      )}
      {hardware.length > 0 && (
        <section aria-labelledby="wanted-hardware" className="wanted-hardware">
          <h2 id="wanted-hardware">Hardware</h2>
          <ul>
            {hardware.map((item) => (
              <li key={item.id}>
                {item.name}{' '}
                <ShoppingAction
                  label={item.name}
                  listed={listed.platforms.has(item.id)}
                  pending={shoppingWrite.isPending}
                  onAdd={() => {
                    addToList({ platform_id: item.id });
                  }}
                />
              </li>
            ))}
          </ul>
          <p className="muted hint">
            Marked wanted on the <Link to="/settings/platforms">Platforms</Link> page.
          </p>
        </section>
      )}
    </section>
  );
}
