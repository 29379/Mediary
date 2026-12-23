import { useState } from 'react';
import { Link } from 'react-router';

import type { CopyOut, EntryOut, PlatformOut, WantLineOut } from '../../shared/api/client.ts';
import { creditsFor } from './credits.ts';
import { ownPlatforms, platformLabel } from './platforms.ts';
import { EnrichPanel, ExternalIdsEditor, WorkMetadata } from './WorkEditor.tsx';

export interface DetailsActions {
  /** COPIES and want lines take their PLATFORM's format (23/12/2026): no format to pick. */
  readonly addCopy: (platformId: string) => void;
  readonly updateCopy: (copy: CopyOut, platformId: string) => void;
  readonly removeCopy: (copy: CopyOut) => void;
  /** WANT lines (stage 31): like copies, plus "Either" (a PLATFORM of kind any). */
  readonly addWantLine: (platformId: string) => void;
  readonly updateWantLine: (line: WantLineOut, platformId: string) => void;
  readonly removeWantLine: (line: WantLineOut) => void;
  readonly pending: boolean;
}

function ExternalLinks({ entry }: { entry: EntryOut }) {
  const ids = entry.work.external_ids;
  const credits = creditsFor(ids.map((id) => id.source));
  return (
    <section aria-labelledby="details-links">
      <h2 id="details-links">External links</h2>
      {ids.length === 0 ? (
        <p className="muted">No external IDs yet.</p>
      ) : (
        <ul className="link-list">
          {ids.map((id) => (
            <li key={`${id.source}:${id.value}`}>
              <span className="muted">{id.source}</span>{' '}
              {id.url ? (
                <a href={id.url} target="_blank" rel="noreferrer noopener">
                  {id.value}
                </a>
              ) : (
                id.value
              )}
            </li>
          ))}
        </ul>
      )}
      {credits.length > 0 && (
        <p className="credits muted">
          {credits.map((credit) => (
            <a key={credit.source} href={credit.url} target="_blank" rel="noreferrer noopener">
              {credit.text}
            </a>
          ))}
        </p>
      )}
      <ExternalIdsEditor entry={entry} />
    </section>
  );
}

const NO = '';

/** A PLATFORM picker. `none` adds a first, empty choice ("No" for want lines). */
function PlatformSelect({
  label,
  value,
  platforms,
  none,
  disabled,
  onChange,
}: {
  label: string;
  value: string;
  platforms: readonly PlatformOut[];
  none?: string;
  disabled?: boolean;
  onChange: (id: string) => void;
}) {
  return (
    <select
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => {
        onChange(event.target.value);
      }}
    >
      {none !== undefined && <option value={NO}>{none}</option>}
      {platforms.map((platform) => (
        <option key={platform.id} value={platform.id}>
          {platformLabel(platform)}
        </option>
      ))}
    </select>
  );
}

/** Adds a COPY on a PLATFORM; the PLATFORM decides physical or digital. */
function AddCopy({
  platforms,
  pending,
  onAdd,
}: {
  platforms: readonly PlatformOut[];
  pending: boolean;
  onAdd: (platformId: string) => void;
}) {
  const [platformId, setPlatformId] = useState(platforms[0]?.id ?? '');
  const chosen = platforms.some((platform) => platform.id === platformId)
    ? platformId
    : (platforms[0]?.id ?? '');
  if (platforms.length === 0) {
    return <p className="muted">No platforms to choose from.</p>;
  }
  return (
    <form
      className="add-copy"
      aria-label="Add a copy"
      onSubmit={(event) => {
        event.preventDefault();
        onAdd(chosen);
      }}
    >
      <PlatformSelect
        label="New copy platform"
        value={chosen}
        platforms={platforms}
        onChange={setPlatformId}
      />
      <button type="submit" disabled={pending || chosen === ''}>
        Add copy
      </button>
    </form>
  );
}

function Ownership({
  entry,
  platforms,
  actions,
}: {
  entry: EntryOut;
  platforms: readonly PlatformOut[];
  actions: DetailsActions;
}) {
  const choices = ownPlatforms(
    platforms,
    entry.copies.map((copy) => copy.platform_id),
  );
  return (
    <section aria-labelledby="details-copies">
      <h2 id="details-copies">Copies</h2>
      {entry.copies.length === 0 ? (
        <p className="muted">Not owned.</p>
      ) : (
        <ul className="copy-list">
          {entry.copies.map((copy) => (
            <li key={copy.id}>
              <PlatformSelect
                label={`Platform of ${copy.platform_name} copy`}
                value={copy.platform_id}
                platforms={choices}
                disabled={actions.pending}
                onChange={(platformId) => {
                  actions.updateCopy(copy, platformId);
                }}
              />
              <button
                type="button"
                className="danger"
                disabled={actions.pending}
                onClick={() => {
                  actions.removeCopy(copy);
                }}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <AddCopy
        platforms={ownPlatforms(platforms)}
        pending={actions.pending}
        onAdd={actions.addCopy}
      />
    </section>
  );
}

/** WANT lines (stage 31): the same PLATFORMS as copies, plus "No" (no line) and "Either" (any
 * platform, any format). Each line is one picker; picking "No" removes it. */
function WantLines({
  entry,
  platforms,
  actions,
}: {
  entry: EntryOut;
  platforms: readonly PlatformOut[];
  actions: DetailsActions;
}) {
  const wanted = new Set(entry.want_lines.map((line) => line.platform_id));
  const first = entry.want_lines.length === 0;
  return (
    <section aria-labelledby="details-want">
      <h2 id="details-want">Want</h2>
      <ul className="copy-list">
        {entry.want_lines.map((line) => (
          <li key={line.id}>
            <PlatformSelect
              label={`Want ${line.platform_name}`}
              value={line.platform_id}
              platforms={platforms.filter(
                (platform) => platform.id === line.platform_id || !wanted.has(platform.id),
              )}
              none="No"
              disabled={actions.pending}
              onChange={(platformId) => {
                if (platformId === NO) {
                  actions.removeWantLine(line);
                } else {
                  actions.updateWantLine(line, platformId);
                }
              }}
            />
            {line.drm_free && <span className="badge">DRM-free</span>}
          </li>
        ))}
        <li>
          <PlatformSelect
            label={first ? 'Want' : 'Also want'}
            value={NO}
            platforms={platforms.filter((platform) => !wanted.has(platform.id))}
            none={first ? 'No' : 'Also want…'}
            disabled={actions.pending}
            onChange={(platformId) => {
              if (platformId !== NO) {
                actions.addWantLine(platformId);
              }
            }}
          />
        </li>
      </ul>
      <p className="muted hint">
        Each platform implies physical or digital; Either means any platform. Every line is listed
        on the <Link to="/wanted">Wanted</Link> page.
      </p>
    </section>
  );
}

export function DetailsTab({
  entry,
  platforms,
  actions,
}: {
  entry: EntryOut;
  platforms: readonly PlatformOut[];
  actions: DetailsActions;
}) {
  return (
    <div className="details-tab">
      <WorkMetadata entry={entry} />
      <EnrichPanel entry={entry} />
      <ExternalLinks entry={entry} />
      <Ownership entry={entry} platforms={platforms} actions={actions} />
      <WantLines entry={entry} platforms={platforms} actions={actions} />
    </div>
  );
}
