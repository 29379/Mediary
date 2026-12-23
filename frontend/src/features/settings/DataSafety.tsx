import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiGet, apiRequest } from '../../shared/api/client.ts';
import { describeFile, exportUrl, friendsCounts, friendsExportUrl } from './storedFiles.ts';

const BACKUPS_KEY = ['backups'] as const;
const EXPORTS_KEY = ['exports'] as const;
/** Exports offered for download; older ones stay in data/exports/. */
const EXPORTS_SHOWN = 5;

function useFiles(kind: 'backups' | 'exports') {
  const client = useQueryClient();
  const key = kind === 'backups' ? BACKUPS_KEY : EXPORTS_KEY;
  const path = kind === 'backups' ? '/api/backups' : '/api/exports';
  const list = useQuery({
    queryKey: [...key],
    queryFn: ({ signal }) => apiGet(path, undefined, signal),
  });
  const create = useMutation({
    mutationFn: () => apiRequest('post', path, {}),
    onSuccess: () => client.invalidateQueries({ queryKey: [...key] }),
  });
  return { list, create };
}

const FRIENDS_EXPORTS_KEY = ['friends', 'exports'] as const;

/** Settings → Data safety: the FRIENDS FILE (stage 40) with its path and counts. */
function FriendsExport() {
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: () => apiRequest('post', '/api/friends/export', {}),
    onSuccess: () => client.invalidateQueries({ queryKey: [...FRIENDS_EXPORTS_KEY] }),
  });
  const made = create.data;
  return (
    <div className="data-safety-block">
      <h3>Export for friends</h3>
      <p className="muted hint">
        A <code>.mediary.json.gz</code> file for friends who use Mediary: your library, statuses,
        sessions, ratings, hall of fame, copies, wants and priorities. Never notes, side datasets,
        tier lists, pins or the shopping list. Entries marked “Hide from friends” are left out (and
        removed from a friend's copy).
      </p>
      <button type="button" disabled={create.isPending} onClick={() => create.mutate()}>
        {create.isPending ? 'Exporting…' : 'Export for friends'}
      </button>
      {made && (
        <div role="status">
          <p>
            Saved{' '}
            <a href={friendsExportUrl(made.file.name)} download>
              {made.file.name}
            </a>{' '}
            at <code>{made.path}</code>.
          </p>
          <p className="muted">{friendsCounts(made.counts)}</p>
        </div>
      )}
      {create.error && (
        <p role="alert" className="error">
          Export failed: {create.error.message}
        </p>
      )}
    </div>
  );
}

/** Settings → Data safety (README §9): a database backup now, and the FULL EXPORT. */
export function DataSafety() {
  const backups = useFiles('backups');
  const exports = useFiles('exports');
  const latest = backups.list.data?.[0];
  return (
    <section className="data-safety" aria-labelledby="data-safety-title">
      <h2 id="data-safety-title">Data safety</h2>

      <div className="data-safety-block">
        <h3>Backups</h3>
        <p className="muted hint">
          A copy of the database is saved in <code>data/backups/</code> every time the server
          starts. Only the newest ones are kept.
        </p>
        <button
          type="button"
          disabled={backups.create.isPending}
          onClick={() => backups.create.mutate()}
        >
          {backups.create.isPending ? 'Backing up…' : 'Back up now'}
        </button>
        {backups.create.isSuccess && <p role="status">Saved {backups.create.data.name}.</p>}
        {backups.create.error && (
          <p role="alert" className="error">
            Backup failed: {backups.create.error.message}
          </p>
        )}
        {backups.list.data &&
          (latest ? (
            <p className="muted">
              Latest: {latest.name} ({describeFile(latest)}), {backups.list.data.length} kept.
            </p>
          ) : (
            <p className="muted">No backups yet.</p>
          ))}
      </div>

      <div className="data-safety-block">
        <h3>Full export</h3>
        <p className="muted hint">
          Everything, private notes included, as JSON plus a CSV per table in one ZIP, saved in{' '}
          <code>data/exports/</code>. Keep it somewhere safe; it doesn't need Mediary to be read.
        </p>
        <button
          type="button"
          disabled={exports.create.isPending}
          onClick={() => exports.create.mutate()}
        >
          {exports.create.isPending ? 'Exporting…' : 'Export everything'}
        </button>
        {exports.create.isSuccess && (
          <p role="status">
            Saved{' '}
            <a href={exportUrl(exports.create.data.name)} download>
              {exports.create.data.name}
            </a>
            .
          </p>
        )}
        {exports.create.error && (
          <p role="alert" className="error">
            Export failed: {exports.create.error.message}
          </p>
        )}
        {exports.list.data && exports.list.data.length > 0 && (
          <ul className="data-safety-files" aria-label="Exports">
            {exports.list.data.slice(0, EXPORTS_SHOWN).map((file) => (
              <li key={file.name}>
                <a href={exportUrl(file.name)} download>
                  {file.name}
                </a>{' '}
                <span className="muted">{describeFile(file)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <FriendsExport />
    </section>
  );
}
