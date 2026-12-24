import { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router';

import { ApiError } from '../../shared/api/client.ts';
import type {
  FriendComparison,
  FriendLibraryItem,
  FriendWorkOut,
  Medium,
} from '../../shared/api/client.ts';
import { useLeaveMissingPage } from '../../shared/ui/lastPages.ts';
import { FriendPresetDashboard } from '../dashboards/index.ts';
import { NONE, PRIORITY_VALUES, formatNumber, MediumSelect } from '../library/index.ts';
import { useAddToBacklog, useComparison, useFriendLibrary, useFriends } from './friendsApi.ts';
import './friends.css';

type Tab = 'library' | 'dashboard' | 'compare';
const TABS: readonly { key: Tab; label: string }[] = [
  { key: 'library', label: 'Library' },
  { key: 'dashboard', label: 'Dashboard' },
  { key: 'compare', label: 'Compare with me' },
];

function stars(value: number | null | undefined): string {
  return value === null || value === undefined ? '–' : `${formatNumber(value)}★`;
}

function WorkTitle({ work }: { work: FriendWorkOut }) {
  return (
    <span className="friend-work">
      <img className="friend-thumb" src={work.thumb} alt="" loading="lazy" decoding="async" />
      <span>
        {work.my_entry_id ? (
          <Link to={`/entries/${work.my_entry_id}`}>{work.title}</Link>
        ) : (
          work.title
        )}
        {work.release_year !== null && <span className="muted"> ({work.release_year})</span>}
      </span>
    </span>
  );
}

function AddToBacklog({ friendId, work }: { friendId: string; work: FriendWorkOut }) {
  const add = useAddToBacklog(friendId);
  const [priority, setPriority] = useState<number | null>(null);
  if (work.my_entry_id) {
    return <span className="muted">In my library</span>;
  }
  if (add.isSuccess) {
    return <Link to={`/entries/${add.data.entry_id}`}>Added ✓</Link>;
  }
  const existing = duplicateEntryId(add.error);
  return (
    <>
      {/* The PRIORITY the new backlog entry gets (K.34, beta round). */}
      <select
        aria-label={`Priority for ${work.title}`}
        value={priority ?? ''}
        disabled={add.isPending}
        onChange={(event) => {
          setPriority(event.target.value ? Number(event.target.value) : null);
        }}
      >
        <option value="">Priority {NONE}</option>
        {PRIORITY_VALUES.map((value) => (
          <option key={value} value={value}>
            Priority {value}
          </option>
        ))}
      </select>{' '}
      <button
        type="button"
        disabled={add.isPending}
        onClick={() => {
          add.mutate({ workId: work.friend_work_id, priority });
        }}
      >
        Add to my backlog
      </button>
      {existing !== null ? (
        <span role="alert">
          {' '}
          Already in <Link to={`/entries/${existing}`}>my library</Link>.
        </span>
      ) : (
        add.error && (
          <span role="alert" className="error">
            {' '}
            {add.error.message}
          </span>
        )
      )}
    </>
  );
}

/** The ENTRY a 409 points to (my copy of the WORK), else null. */
function duplicateEntryId(error: Error | null): string | null {
  if (!(error instanceof ApiError) || error.status !== 409) {
    return null;
  }
  const detail = error.detail as { entry_id?: string | null } | null;
  return detail?.entry_id ?? null;
}

function owned(item: FriendLibraryItem): string {
  const lines = [
    ...item.copies.map((c) => (c.format ? `${c.platform} (${c.format})` : c.platform)),
    ...item.want_lines.map((w) => `wants ${w.platform}`),
  ];
  return lines.join(', ');
}

function FriendLibrary({ friendId, medium }: { friendId: string; medium: Medium }) {
  const library = useFriendLibrary(friendId, medium);
  useLeaveMissingPage(library.error, '/friends');
  if (library.isPending) {
    return <p>Loading…</p>;
  }
  if (library.error) {
    return (
      <p role="alert" className="error">
        {library.error.message}
      </p>
    );
  }
  if (library.data.items.length === 0) {
    return <p className="muted">No entries of this medium.</p>;
  }
  return (
    <table className="friend-table">
      <thead>
        <tr>
          <th>Title</th>
          <th>Status</th>
          <th>Quality</th>
          <th>Enjoyment</th>
          <th>Owned</th>
          <th />
        </tr>
      </thead>
      <tbody>
        {library.data.items.map((item) => (
          <tr key={item.friend_work_id}>
            <td>
              <WorkTitle work={item} />
              {item.all_time && <span aria-label="All-time list"> 🏆</span>}
              {item.period_favourite && <span aria-label="Period favourite"> ❤️</span>}
            </td>
            <td>{item.status.replace('_', ' ')}</td>
            <td>{stars(item.theirs.quality)}</td>
            <td>{stars(item.theirs.enjoyment)}</td>
            <td className="muted">{owned(item)}</td>
            <td>
              <AddToBacklog friendId={friendId} work={item} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Similarity({ data }: { data: FriendComparison }) {
  return (
    <dl className="friend-similarity">
      {(['quality', 'enjoyment'] as const).map((rating) => {
        const r = data.similarity[rating];
        return (
          <div key={rating}>
            <dt>{rating === 'quality' ? 'Quality' : 'Enjoyment'} similarity</dt>
            <dd>
              {r === null || r === undefined
                ? `not enough overlap (${String(data.shared_rated[rating] ?? 0)} of ${String(data.min_shared)} shared ratings)`
                : `${formatNumber(r)} (Pearson, ${String(data.shared_rated[rating] ?? 0)} works)`}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function Comparison({ friendId, medium }: { friendId: string; medium: Medium }) {
  const comparison = useComparison(friendId, medium);
  if (comparison.isPending) {
    return <p>Loading…</p>;
  }
  if (comparison.error) {
    return (
      <p role="alert" className="error">
        {comparison.error.message}
      </p>
    );
  }
  const data = comparison.data;
  return (
    <div className="friend-compare">
      <p>
        {data.friend_name} and I share {data.shared} {data.shared === 1 ? 'work' : 'works'}.
      </p>
      <Similarity data={data} />
      {(['quality', 'enjoyment'] as const).map((rating) => (
        <section key={rating}>
          <h2>Biggest disagreements: {rating}</h2>
          {(data.disagreements[rating] ?? []).length === 0 ? (
            <p className="muted">None.</p>
          ) : (
            <ul className="friend-list">
              {(data.disagreements[rating] ?? []).map((d) => (
                <li key={d.work.friend_work_id}>
                  <WorkTitle work={d.work} /> — them {stars(d.work.theirs[rating])}, me{' '}
                  {stars(d.work.mine?.[rating])} ({d.difference > 0 ? '+' : ''}
                  {formatNumber(d.difference)})
                </li>
              ))}
            </ul>
          )}
        </section>
      ))}
      <section>
        <h2>Shared favourites</h2>
        {data.shared_favourites.length === 0 ? (
          <p className="muted">None.</p>
        ) : (
          <ul className="friend-list">
            {data.shared_favourites.map((work) => (
              <li key={work.friend_work_id}>
                <WorkTitle work={work} />
              </li>
            ))}
          </ul>
        )}
      </section>
      <section>
        <h2>Their picks I don't have</h2>
        {data.picks.length === 0 ? (
          <p className="muted">None.</p>
        ) : (
          <ul className="friend-list">
            {data.picks.map((work) => (
              <li key={work.friend_work_id}>
                <WorkTitle work={work} />{' '}
                <span className="muted">
                  Q {stars(work.theirs.quality)} · E {stars(work.theirs.enjoyment)}
                  {work.theirs.favourite ? ' · ❤️' : ''}
                </span>{' '}
                <AddToBacklog friendId={friendId} work={work} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

/** One friend: their library, their preset dashboard and the comparison with me (stage 42). */
export function FriendPage() {
  const { friendId = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const friends = useFriends();
  const [medium, setMedium] = useState<Medium>('game');
  const tab = (TABS.find((t) => t.key === params.get('tab'))?.key ?? 'library') as Tab;
  const friend = friends.data?.find((f) => f.id === friendId);
  if (friends.isPending) {
    return <p>Loading…</p>;
  }
  if (!friend) {
    return (
      <section className="friends-page">
        <p>
          This friend is not here any more. <Link to="/friends">Back to Friends</Link>
        </p>
      </section>
    );
  }
  return (
    <section className="friends-page" aria-labelledby="friend-title">
      <p>
        <Link to="/friends">← Friends</Link>
      </p>
      <h1 id="friend-title">{friend.name}</h1>
      <div className="friend-tabs" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setParams({ tab: t.key }, { replace: true })}
          >
            {t.label}
          </button>
        ))}
      </div>
      {tab === 'dashboard' ? (
        <FriendPresetDashboard friendId={friend.id} medium={medium} onMedium={setMedium} />
      ) : (
        <>
          <div className="dash-filters">
            <MediumSelect value={medium} onChange={setMedium} />
          </div>
          {tab === 'library' ? (
            <FriendLibrary friendId={friend.id} medium={medium} />
          ) : (
            <Comparison friendId={friend.id} medium={medium} />
          )}
        </>
      )}
    </section>
  );
}
