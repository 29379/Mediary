import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router';

import type { ToCheckOut } from '../../shared/api/client.ts';
import { COVER_ASPECT, COVER_RATIO } from '../library/index.ts';
import { CandidateGrid } from './CandidateGrid.tsx';
import { coverMeta } from './coverInfo.ts';
import { useCoverActions, useEntryMedium, useToCheck } from './coversApi.ts';
import { CoverStatus } from './CoverTab.tsx';
import { CropEditor } from './CropEditor.tsx';
import './covers.css';

/** One queue item: accept, re-crop by hand, choose another, or skip. */
function CheckItem({ item, onSkip }: { item: ToCheckOut; onSkip: () => void }) {
  const client = useQueryClient();
  const { cover } = item;
  const actions = useCoverActions(cover.entry_id, () =>
    client.invalidateQueries({ queryKey: ['entry', cover.entry_id] }),
  );
  const medium = useEntryMedium(cover.entry_id).data ?? null;
  const [cropping, setCropping] = useState(false);
  const [choosing, setChoosing] = useState(false);

  return (
    <article className="check-item" aria-label={item.title}>
      <h2>
        <Link to={`/entries/${cover.entry_id}`}>{item.title}</Link>
        {item.year !== null && <span className="muted"> ({String(item.year)})</span>}
      </h2>
      <div className="check-images">
        <figure>
          <img
            src={cover.files?.full ?? cover.original}
            alt="Current crop"
            style={medium ? { aspectRatio: COVER_RATIO[medium] } : undefined}
          />
          <figcaption className="muted">Crop · {coverMeta(cover)}</figcaption>
        </figure>
        <figure>
          <img src={cover.original} alt="Original image" className="check-original" />
          <figcaption className="muted">
            Original · {String(cover.width)} × {String(cover.height)}
          </figcaption>
        </figure>
      </div>
      <div className="form-actions">
        <button
          type="button"
          className="primary"
          disabled={actions.busy}
          onClick={() => {
            actions.accept(cover.id);
          }}
        >
          Accept
        </button>
        <button
          type="button"
          disabled={actions.busy || medium === null}
          onClick={() => {
            setCropping(true);
          }}
        >
          Re-crop by hand
        </button>
        <button
          type="button"
          aria-pressed={choosing}
          onClick={() => {
            setChoosing((open) => !open);
          }}
        >
          Choose another
        </button>
        <button type="button" disabled={actions.busy} onClick={onSkip}>
          Skip
        </button>
      </div>
      <CoverStatus actions={actions} />
      {choosing && (
        <CandidateGrid
          entryId={cover.entry_id}
          busy={actions.busy}
          onChoose={(url) => {
            actions.chooseUrl(url);
            setChoosing(false);
          }}
        />
      )}
      {cropping && medium !== null && (
        <CropEditor
          src={cover.original}
          width={cover.width}
          height={cover.height}
          ratio={COVER_ASPECT[medium]}
          pending={actions.busy}
          onCrop={(box) => {
            actions.crop(cover.id, box);
            setCropping(false);
          }}
          onCancel={() => {
            setCropping(false);
          }}
        />
      )}
    </article>
  );
}

/**
 * COVERS TO CHECK (`/covers/to-check`): steps through current covers whose auto-crop was unsure.
 * A handled cover leaves the queue when it refetches; skipped ones wait until "Show skipped".
 */
export function ToCheckPage() {
  const queue = useToCheck();
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(() => new Set());
  const items = queue.data ?? [];
  const remaining = items.filter((item) => !skipped.has(item.cover.id));
  const current = remaining[0] ?? null;
  const skippedCount = items.length - remaining.length;

  return (
    <section className="page covers-ui to-check-page">
      <h1>Covers to check</h1>
      {queue.isPending && <p className="muted">Loading…</p>}
      {queue.isError && (
        <p role="alert" className="error">
          Couldn't load the queue: {queue.error.message}
        </p>
      )}
      {queue.data && (
        <p className="muted">
          {remaining.length} to check
          {skippedCount > 0 && ` · ${String(skippedCount)} skipped`}
        </p>
      )}
      {current && (
        <CheckItem
          key={current.cover.id}
          item={current}
          onSkip={() => {
            setSkipped((before) => new Set(before).add(current.cover.id));
          }}
        />
      )}
      {queue.data && current === null && (
        <p>
          Nothing left to check.{' '}
          {skippedCount > 0 && (
            <button
              type="button"
              onClick={() => {
                setSkipped(new Set());
              }}
            >
              Show skipped
            </button>
          )}
        </p>
      )}
    </section>
  );
}
