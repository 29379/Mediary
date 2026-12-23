import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router';

import type { FriendOut, Medium } from '../../shared/api/client.ts';
import { useJobTask } from '../../shared/api/jobs.ts';
import { FRIENDS_KEY } from '../../shared/api/queryKeys.ts';
import { mediumLabel } from '../library/index.ts';
import { startFriendImport, useFriends, useRemoveFriend } from './friendsApi.ts';
import './friends.css';

function entryCounts(friend: FriendOut): string {
  const parts = Object.entries(friend.entries).map(
    ([medium, n]) => `${String(n)} ${mediumLabel(medium as Medium).toLowerCase()}`,
  );
  return parts.length > 0 ? parts.join(' · ') : 'no entries';
}

function ImportFriend() {
  const client = useQueryClient();
  const [path, setPath] = useState('');
  const [name, setName] = useState('');
  const task = useJobTask(() => client.invalidateQueries({ queryKey: [FRIENDS_KEY] }));
  const result = task.result?.result as { friend_name?: string; created?: boolean } | undefined;
  return (
    <form
      className="friends-import"
      onSubmit={(event) => {
        event.preventDefault();
        task.run(() => startFriendImport(path.trim(), name.trim() || null));
      }}
    >
      <h2>Import a friend's file</h2>
      <p className="muted hint">
        The path of a <code>.mediary.json.gz</code> file on this PC, inside one of the import
        folders (settings: <code>[imports] roots</code>). Importing a newer file of the same friend
        updates them.
      </p>
      <label>
        File path
        <input value={path} onChange={(event) => setPath(event.target.value)} required />
      </label>
      <label>
        Name (optional)
        <input value={name} maxLength={60} onChange={(event) => setName(event.target.value)} />
      </label>
      <button type="submit" disabled={task.running || path.trim() === ''}>
        {task.running ? 'Importing…' : 'Import'}
      </button>
      {task.job && task.running && task.job.message && <p className="muted">{task.job.message}</p>}
      {task.result?.status === 'succeeded' && result && (
        <p role="status">
          {result.created ? 'Added' : 'Updated'} {result.friend_name}.
        </p>
      )}
      {(task.error || task.result?.status === 'failed') && (
        <p role="alert" className="error">
          {task.error?.message ?? task.result?.message ?? 'The import failed.'}
        </p>
      )}
    </form>
  );
}

function FriendRow({ friend }: { friend: FriendOut }) {
  const remove = useRemoveFriend();
  const [confirming, setConfirming] = useState(false);
  return (
    <li className="friend-row">
      <Link to={`/friends/${friend.id}`} className="friend-name">
        {friend.name}
      </Link>
      <span className="muted">{entryCounts(friend)}</span>
      {friend.last_exported_at && (
        <span className="muted">file from {friend.last_exported_at.slice(0, 10)}</span>
      )}
      {confirming ? (
        <span className="friend-confirm">
          Remove {friend.name} and their data?{' '}
          <button type="button" onClick={() => remove.mutate(friend.id)}>
            Remove
          </button>{' '}
          <button type="button" onClick={() => setConfirming(false)}>
            Cancel
          </button>
        </span>
      ) : (
        <button type="button" onClick={() => setConfirming(true)}>
          Remove…
        </button>
      )}
    </li>
  );
}

/** The Friends tab (stage 41-42): imported friends, importing a file, removing a friend. */
export function FriendsPage() {
  const friends = useFriends();
  return (
    <section className="friends-page" aria-labelledby="friends-title">
      <h1 id="friends-title">Friends</h1>
      {friends.isPending && <p>Loading…</p>}
      {friends.error && (
        <p role="alert" className="error">
          {friends.error.message}
        </p>
      )}
      {friends.data && friends.data.length === 0 && (
        <p className="muted">
          No friends yet. Ask a friend for their file (Settings → Data safety → Export for friends),
          save it in an import folder and import it below.
        </p>
      )}
      {friends.data && friends.data.length > 0 && (
        <ul className="friend-list">
          {friends.data.map((friend) => (
            <FriendRow key={friend.id} friend={friend} />
          ))}
        </ul>
      )}
      <ImportFriend />
    </section>
  );
}
