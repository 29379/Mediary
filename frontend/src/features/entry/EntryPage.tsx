import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router';

import {
  apiRequest,
  type CopyOut,
  type EntryOut,
  type PeriodOut,
  type PlatformOut,
  type SessionIn,
  type SessionOut,
  type SessionUpdateOut,
  type WantLineOut,
} from '../../shared/api/client.ts';
import { useBackStep } from '../../shared/ui/returnPoint.ts';
import { CoverTab } from '../covers/index.ts';
import { SideDatasetCards, useLinkedSubjects } from '../side-datasets/index.ts';
import { DeleteEntryDialog } from './DeleteEntryDialog.tsx';
import { MergeEntryDialog } from './MergeEntryDialog.tsx';
import { DetailsTab, type DetailsActions } from './DetailsTab.tsx';
import {
  entryKey,
  useDeleteEntry,
  useEntry,
  useEntryWrite,
  useHallOfFame,
  useHofActions,
  usePeriods,
  usePlatforms,
} from './entryApi.ts';
import './entry.css';
import { EntryHeader, type HeaderActions } from './EntryHeader.tsx';
import { HofConflictDialog } from './HofDialogs.tsx';
import { ownPlatforms, platformsForEntry } from './platforms.ts';
import { SessionsTab, type SessionActions } from './SessionsTab.tsx';

type Tab = 'sessions' | 'details' | 'cover' | 'side';
const TABS: readonly { key: Tab; label: string }[] = [
  { key: 'sessions', label: 'Sessions' },
  { key: 'details', label: 'Details' },
  { key: 'cover', label: 'Cover' },
];
/** Shown only when a SIDE DATASET subject is linked to the entry. */
const SIDE_TAB: { key: Tab; label: string } = { key: 'side', label: 'Side datasets' };

const EMPTY_PERIODS: readonly PeriodOut[] = [];
const EMPTY_PLATFORMS: readonly PlatformOut[] = [];

function ErrorAlert({ error, onDismiss }: { error: Error; onDismiss: () => void }) {
  return (
    <p role="alert" className="error">
      {error.message}{' '}
      <button type="button" onClick={onDismiss}>
        Dismiss
      </button>
    </p>
  );
}

function EntryDetail({ entry }: { entry: EntryOut }) {
  const [tab, setTab] = useState<Tab>('sessions');
  const client = useQueryClient();
  const periods = usePeriods().data ?? EMPTY_PERIODS;
  const allPlatforms = usePlatforms().data ?? EMPTY_PLATFORMS;
  const platforms = useMemo(() => platformsForEntry(allPlatforms, entry), [allPlatforms, entry]);
  const write = useEntryWrite(entry.id);
  const hof = useHofActions(entry);
  const hofLists = useHallOfFame(entry.work.medium, true).data;
  const deletion = useDeleteEntry(entry);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [merging, setMerging] = useState(false);
  const pending = write.isPending || hof.pending || deletion.isPending;
  const entryParams = { entry_id: entry.id };
  const linked = useLinkedSubjects(entry.id);
  const tabs = linked.length > 0 ? [...TABS, SIDE_TAB] : TABS;

  const run = (task: () => Promise<EntryOut>) => {
    write.mutate(task);
  };
  const offerSessionTrims = (session: SessionOut, updated: EntryOut) => {
    if ('over_cap_periods' in updated) {
      hof.offerTrims(session.id, (updated as SessionUpdateOut).over_cap_periods);
    }
  };

  const headerActions: HeaderActions = {
    setPriority: (priority) => {
      run(() =>
        apiRequest('patch', '/api/entries/{entry_id}', { params: entryParams, body: { priority } }),
      );
    },
    toggleAllTime: () => {
      const target = { kind: 'all_time', entryId: entry.id } as const;
      if (entry.hof.all_time) {
        hof.remove(target);
      } else {
        hof.addTo(target);
      }
    },
    askDelete: () => {
      setConfirmDelete(true);
    },
    askMerge: () => {
      setMerging(true);
    },
    setHidden: (hidden) => {
      run(() =>
        apiRequest('patch', '/api/entries/{entry_id}', {
          params: entryParams,
          body: { hidden_from_friends: hidden },
        }),
      );
    },
    setProtected: (value) => {
      run(() =>
        apiRequest('patch', '/api/entries/{entry_id}', {
          params: entryParams,
          body: { protected: value },
        }),
      );
    },
    pending,
  };

  const sessionActions: SessionActions = {
    update: (session: SessionOut, body: SessionIn, onDone) => {
      // A PERIOD change can leave a ❤️ list over its cap (stage 49): offer the trim at once.
      write.mutate(
        () =>
          apiRequest('patch', '/api/sessions/{session_id}', {
            params: { session_id: session.id },
            body,
          }),
        {
          onSuccess: (updated) => {
            offerSessionTrims(session, updated);
            onDone?.(null);
          },
          onError: (error) => {
            if (onDone) {
              write.reset(); // the editor shows the error next to the kept draft (stage 51)
              onDone(error);
            }
          },
        },
      );
    },
    confirmSplit: (session) => {
      run(() =>
        apiRequest('patch', '/api/sessions/{session_id}', {
          params: { session_id: session.id },
          body: { confirm_split: true },
        }),
      );
    },
    add: () => {
      run(() => apiRequest('post', '/api/entries/{entry_id}/sessions', { params: entryParams }));
    },
    remove: (session) => {
      // Losing a played session can shrink a PERIOD's ❤️ cap (stage 51).
      write.mutate(
        () =>
          apiRequest('delete', '/api/sessions/{session_id}', {
            params: { session_id: session.id },
          }),
        {
          onSuccess: (updated) => {
            offerSessionTrims(session, updated);
          },
        },
      );
    },
    toggleFavourite: (target, isFavourite) => {
      if (isFavourite) {
        hof.remove(target);
      } else {
        hof.addTo(target);
      }
    },
    slots: (periodId) => hofLists?.periods.find((p) => p.period_id === periodId) ?? null,
    pending,
  };

  const detailsActions: DetailsActions = {
    addCopy: (platformId: string) => {
      run(() =>
        apiRequest('post', '/api/entries/{entry_id}/copies', {
          params: entryParams,
          body: { platform_id: platformId },
        }),
      );
    },
    updateCopy: (copy: CopyOut, platformId: string) => {
      run(() =>
        apiRequest('patch', '/api/copies/{copy_id}', {
          params: { copy_id: copy.id },
          body: { platform_id: platformId },
        }),
      );
    },
    removeCopy: (copy: CopyOut) => {
      run(() => apiRequest('delete', '/api/copies/{copy_id}', { params: { copy_id: copy.id } }));
    },
    addWantLine: (platformId: string) => {
      run(() =>
        apiRequest('post', '/api/entries/{entry_id}/want-lines', {
          params: entryParams,
          body: { platform_id: platformId },
        }),
      );
    },
    updateWantLine: (line: WantLineOut, platformId: string) => {
      run(() =>
        apiRequest('patch', '/api/want-lines/{line_id}', {
          params: { line_id: line.id },
          body: { platform_id: platformId },
        }),
      );
    },
    removeWantLine: (line: WantLineOut) => {
      run(() =>
        apiRequest('delete', '/api/want-lines/{line_id}', { params: { line_id: line.id } }),
      );
    },
    pending,
  };

  const error = write.error ?? hof.error ?? deletion.error;
  return (
    <>
      <EntryHeader entry={entry} actions={headerActions} />
      {error && (
        <ErrorAlert
          error={error}
          onDismiss={() => {
            write.reset();
            hof.resetError();
            deletion.reset();
          }}
        />
      )}
      <div className="entry-tabs" role="tablist" aria-label="Entry sections">
        {tabs.map(({ key, label }) => (
          <button
            key={key}
            type="button"
            role="tab"
            id={`entry-tab-${key}`}
            aria-selected={tab === key}
            aria-controls={`entry-panel-${key}`}
            onClick={() => {
              setTab(key);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`entry-panel-${tab}`} aria-labelledby={`entry-tab-${tab}`}>
        {tab === 'sessions' && (
          <SessionsTab
            entry={entry}
            periods={periods}
            platforms={ownPlatforms(
              platforms,
              entry.sessions.flatMap((session) =>
                session.platform_id ? [session.platform_id] : [],
              ),
            )}
            actions={sessionActions}
          />
        )}
        {tab === 'details' && (
          <DetailsTab entry={entry} platforms={platforms} actions={detailsActions} />
        )}
        {tab === 'cover' && (
          <CoverTab
            entry={entry}
            onChanged={() => client.invalidateQueries({ queryKey: [...entryKey(entry.id)] })}
          />
        )}
        {tab === 'side' && <SideDatasetCards linked={linked} />}
      </div>
      {confirmDelete && (
        <DeleteEntryDialog
          entry={entry}
          pending={deletion.isPending}
          onConfirm={() => {
            setConfirmDelete(false);
            deletion.mutate();
          }}
          onCancel={() => {
            setConfirmDelete(false);
          }}
        />
      )}
      {merging && (
        <MergeEntryDialog
          entry={entry}
          onClose={() => {
            setMerging(false);
          }}
        />
      )}
      {hof.prompt && (
        <HofConflictDialog
          prompt={hof.prompt}
          medium={entry.work.medium}
          pending={hof.pending}
          onReplace={(replaceId) => {
            if (hof.prompt) {
              hof.addTo(hof.prompt.target, replaceId);
            }
          }}
          onTrim={(removeIds) => {
            if (hof.prompt) {
              hof.trimAndAdd(hof.prompt, removeIds);
            }
          }}
          onCancel={hof.dismiss}
        />
      )}
    </>
  );
}

/** `/entries/:entryId`: cover header, Sessions / Details / Cover tabs, HALL OF FAME controls. */
export function EntryPage() {
  const { entryId = '' } = useParams();
  const entry = useEntry(entryId);
  const medium = entry.data?.work.medium ?? 'game';
  const navigate = useNavigate();
  // Back to the exact page (and scroll position) the entry was opened from (ADR-0022); an
  // entry opened directly has no such page and links to its library instead.
  const backStep = useBackStep();
  return (
    <div className="entry-page">
      <nav className="entry-back">
        {backStep === null ? (
          <Link to={`/library/${medium}`}>← Library</Link>
        ) : (
          <button
            type="button"
            className="link-button"
            onClick={() => {
              void navigate(backStep);
            }}
          >
            ← Go back
          </button>
        )}
      </nav>
      {entry.isPending && <p className="muted">Loading…</p>}
      {entry.error && (
        <p role="alert" className="error">
          Couldn't load the entry: {entry.error.message}
        </p>
      )}
      {entry.data && <EntryDetail entry={entry.data} />}
    </div>
  );
}
