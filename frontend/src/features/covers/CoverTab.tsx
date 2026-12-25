import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { Link } from 'react-router';

import type { CoverOut, EntryOut } from '../../shared/api/client.ts';
import { COVER_ASPECT, COVER_RATIO } from '../library/index.ts';
import { CandidateGrid } from './CandidateGrid.tsx';
import { coverMeta, currentCover, firstImage } from './coverInfo.ts';
import { useCoverActions, type CoverActions } from './coversApi.ts';
import { CropEditor } from './CropEditor.tsx';
import './covers.css';

function CoverFlags({ cover }: { cover: CoverOut }) {
  return (
    <span className="candidate-flags">
      {cover.current && <span className="flag">current</span>}
      {cover.rejected && <span className="flag danger">rejected</span>}
      {cover.to_check && <span className="flag warn">to check</span>}
    </span>
  );
}

/** The cover history, newest first. */
function History({ covers, actions }: { covers: readonly CoverOut[]; actions: CoverActions }) {
  const newest = [...covers].sort((a, b) => b.fetched_at.localeCompare(a.fetched_at));
  return (
    <ul className="cover-history" aria-label="Cover history">
      {newest.map((cover) => (
        <li key={cover.id}>
          {cover.files ? (
            <img src={cover.files.thumb} alt="" loading="lazy" />
          ) : (
            <span className="history-blank" />
          )}
          <span className="history-text">
            <span>{coverMeta(cover)}</span>
            <CoverFlags cover={cover} />
          </span>
          <span className="form-actions">
            <a href={cover.original} target="_blank" rel="noreferrer">
              Original
            </a>
            {!cover.current && (
              <button
                type="button"
                disabled={actions.busy}
                onClick={() => {
                  actions.chooseCover(cover.id);
                }}
              >
                Use
              </button>
            )}
            {!cover.rejected && (
              <button
                type="button"
                className="danger"
                disabled={actions.busy}
                onClick={() => {
                  actions.reject(cover.id);
                }}
              >
                Reject
              </button>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Job progress, the last result and errors. */
export function CoverStatus({ actions }: { actions: CoverActions }) {
  const text = actions.progress ?? actions.notice;
  return (
    <>
      <p role="status" className="cover-status muted">
        {text}
      </p>
      {actions.error && (
        <p role="alert" className="error">
          {actions.error.message}{' '}
          <button type="button" onClick={actions.clear}>
            Dismiss
          </button>
        </p>
      )}
    </>
  );
}

/**
 * The entry page's Cover tab (README §8): the current cover and its history, re-fetch,
 * "choose another", upload / paste, manual or automatic re-crop, reject.
 */
export function CoverTab({ entry, onChanged }: { entry: EntryOut; onChanged: () => unknown }) {
  const actions = useCoverActions(entry.id, onChanged);
  const [choosing, setChoosing] = useState(false);
  const [cropId, setCropId] = useState<string | null>(null);
  const [pasteHint, setPasteHint] = useState<string | null>(null);
  const current = currentCover(entry.covers);
  const cropping = entry.covers.find((cover) => cover.id === cropId) ?? null;
  const medium = entry.work.medium;

  const uploadImage = (image: Blob) => {
    setPasteHint(null);
    actions.upload(image, setCropId);
  };

  // Ctrl+V anywhere on the page while this tab is open uploads a pasted image.
  const onPaste = useRef<(event: ClipboardEvent) => void>(() => undefined);
  useEffect(() => {
    onPaste.current = (event: ClipboardEvent) => {
      const image = firstImage(event.clipboardData?.files);
      if (image) {
        event.preventDefault();
        uploadImage(image);
      } else {
        setPasteHint('The clipboard has no image.');
      }
    };
  });
  useEffect(() => {
    const listener = (event: ClipboardEvent) => {
      onPaste.current(event);
    };
    document.addEventListener('paste', listener);
    return () => {
      document.removeEventListener('paste', listener);
    };
  }, []);

  const onFile = (event: ChangeEvent<HTMLInputElement>) => {
    const image = firstImage(event.target.files);
    event.target.value = '';
    if (image) {
      uploadImage(image);
    }
  };

  return (
    <section className="cover-tab covers-ui">
      <div className="cover-current">
        <img
          src={current?.files?.full ?? entry.cover.tile}
          alt={current ? 'Current cover' : 'No cover (title tile)'}
          style={{ aspectRatio: COVER_RATIO[medium] }}
        />
        <div className="cover-current-info">
          {current ? (
            <>
              <p>{coverMeta(current)}</p>
              {current.to_check && (
                <p className="warn-text">
                  The auto-crop was unsure: this cover is in{' '}
                  <Link to="/covers/to-check">Covers to check</Link>.{' '}
                  <button
                    type="button"
                    disabled={actions.busy}
                    onClick={() => {
                      actions.accept(current.id);
                    }}
                  >
                    Crop is fine
                  </button>
                </p>
              )}
            </>
          ) : (
            <p className="muted">No cover yet: a TITLE TILE stands in.</p>
          )}
          <div className="form-actions">
            <button type="button" disabled={actions.busy} onClick={actions.fetch}>
              Re-fetch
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
            <label className={`upload-button${actions.busy ? ' disabled' : ''}`}>
              Upload…
              <input
                type="file"
                accept="image/*"
                className="visually-hidden"
                disabled={actions.busy}
                onChange={onFile}
              />
            </label>
            {current && (
              <>
                <button
                  type="button"
                  disabled={actions.busy}
                  onClick={() => {
                    setCropId(current.id);
                  }}
                >
                  Crop by hand
                </button>
                <button
                  type="button"
                  disabled={actions.busy}
                  onClick={() => {
                    actions.autoCrop(current.id);
                  }}
                >
                  Auto-crop again
                </button>
                <button
                  type="button"
                  disabled={actions.busy}
                  title="Show the generated title tile instead; the image stays in the history"
                  onClick={() => {
                    actions.showTitleTile();
                  }}
                >
                  Use title tile
                </button>
                <button
                  type="button"
                  className="danger"
                  disabled={actions.busy}
                  onClick={() => {
                    actions.reject(current.id);
                  }}
                >
                  Reject
                </button>
              </>
            )}
          </div>
          <p className="hint muted">Or paste an image (Ctrl+V) while this tab is open.</p>
          {pasteHint && <p className="hint muted">{pasteHint}</p>}
          <CoverStatus actions={actions} />
        </div>
      </div>
      {choosing && (
        <CandidateGrid
          entryId={entry.id}
          busy={actions.busy}
          onChoose={(url) => {
            actions.chooseUrl(url);
            setChoosing(false);
          }}
        />
      )}
      <h2 className="cover-heading">History</h2>
      {entry.covers.length === 0 ? (
        <p className="muted">No cover has been fetched or uploaded yet.</p>
      ) : (
        <History covers={entry.covers} actions={actions} />
      )}
      {cropping && (
        <CropEditor
          src={cropping.original}
          width={cropping.width}
          height={cropping.height}
          ratio={COVER_ASPECT[medium]}
          pending={actions.busy}
          onCrop={(box) => {
            actions.crop(cropping.id, box);
            setCropId(null);
          }}
          onCancel={() => {
            setCropId(null);
          }}
        />
      )}
    </section>
  );
}
