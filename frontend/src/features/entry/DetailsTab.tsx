import { useState } from 'react';
import { Link } from 'react-router';

import type {
  CopyFormat,
  CopyOut,
  EntryOut,
  PlatformOut,
  WantLineOut,
} from '../../shared/api/client.ts';
import { FORMAT_LABELS } from '../library/index.ts';
import { creditsFor } from './credits.ts';
import { impliedFormat } from './platforms.ts';
import { EnrichPanel, ExternalIdsEditor, WorkMetadata } from './WorkEditor.tsx';

export interface LineChanges {
  readonly platformId?: string;
  readonly format?: CopyFormat;
}

export interface DetailsActions {
  readonly addCopy: (platformId: string, format: CopyFormat) => void;
  readonly updateCopy: (
    copy: CopyOut,
    changes: { platformId?: string; format?: CopyFormat },
  ) => void;
  readonly removeCopy: (copy: CopyOut) => void;
  /** WANT lines (stage 31): like copies, PLATFORM + physical | digital. */
  readonly addWantLine: (platformId: string, format: CopyFormat) => void;
  readonly updateWantLine: (line: WantLineOut, changes: LineChanges) => void;
  readonly removeWantLine: (line: WantLineOut) => void;
  readonly pending: boolean;
}

const FORMATS: readonly CopyFormat[] = ['physical', 'digital'];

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

function PlatformSelect({
  label,
  value,
  platforms,
  onChange,
}: {
  label: string;
  value: string;
  platforms: readonly PlatformOut[];
  onChange: (id: string) => void;
}) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(event) => {
        onChange(event.target.value);
      }}
    >
      {platforms.map((platform) => (
        <option key={platform.id} value={platform.id}>
          {platform.name}
        </option>
      ))}
    </select>
  );
}

function FormatSelect({
  label,
  value,
  implied,
  onChange,
}: {
  label: string;
  value: CopyFormat;
  /** The format the PLATFORM decides (a Blu-ray is physical): shown, not picked. */
  implied: CopyFormat | null;
  onChange: (format: CopyFormat) => void;
}) {
  if (implied !== null) {
    return (
      <span className="copy-format" aria-label={label}>
        {FORMAT_LABELS[implied]}
      </span>
    );
  }
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(event) => {
        onChange(event.target.value as CopyFormat);
      }}
    >
      {FORMATS.map((format) => (
        <option key={format} value={format}>
          {FORMAT_LABELS[format]}
        </option>
      ))}
    </select>
  );
}

/** A PLATFORM + format form that adds a COPY or a want line (`noun`: "copy", "want line"). */
function AddLine({
  noun,
  platforms,
  pending,
  onAdd,
}: {
  noun: string;
  platforms: readonly PlatformOut[];
  pending: boolean;
  onAdd: (platformId: string, format: CopyFormat) => void;
}) {
  const [platformId, setPlatformId] = useState(platforms[0]?.id ?? '');
  const [format, setFormat] = useState<CopyFormat>('digital');
  if (platforms.length === 0) {
    return <p className="muted">No platforms to choose from.</p>;
  }
  return (
    <form
      className="add-copy"
      aria-label={`Add a ${noun}`}
      onSubmit={(event) => {
        event.preventDefault();
        onAdd(platformId, impliedFormat(platforms, platformId) ?? format);
      }}
    >
      <PlatformSelect
        label={`New ${noun} platform`}
        value={platformId}
        platforms={platforms}
        onChange={setPlatformId}
      />
      <FormatSelect
        label={`New ${noun} format`}
        value={format}
        implied={impliedFormat(platforms, platformId)}
        onChange={setFormat}
      />
      <button type="submit" disabled={pending || platformId === ''}>
        Add {noun}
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
                platforms={platforms}
                onChange={(platformId) => {
                  actions.updateCopy(copy, { platformId });
                }}
              />
              <FormatSelect
                label={`Format of ${copy.platform_name} copy`}
                value={copy.format}
                implied={impliedFormat(platforms, copy.platform_id)}
                onChange={(format) => {
                  actions.updateCopy(copy, { format });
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
      <AddLine
        noun="copy"
        platforms={platforms}
        pending={actions.pending}
        onAdd={actions.addCopy}
      />
    </section>
  );
}

/** WANT lines (stage 31): each a PLATFORM + format; "either" is two lines, none = not wanted. */
function WantLines({
  entry,
  platforms,
  actions,
}: {
  entry: EntryOut;
  platforms: readonly PlatformOut[];
  actions: DetailsActions;
}) {
  return (
    <section aria-labelledby="details-want">
      <h2 id="details-want">Want</h2>
      {entry.want_lines.length === 0 ? (
        <p className="muted">Not wanted.</p>
      ) : (
        <ul className="copy-list">
          {entry.want_lines.map((line) => (
            <li key={line.id}>
              <PlatformSelect
                label={`Platform of ${line.platform_name} want line`}
                value={line.platform_id}
                platforms={platforms}
                onChange={(platformId) => {
                  actions.updateWantLine(line, { platformId });
                }}
              />
              <FormatSelect
                label={`Format of ${line.platform_name} want line`}
                value={line.format}
                implied={impliedFormat(platforms, line.platform_id)}
                onChange={(format) => {
                  actions.updateWantLine(line, { format });
                }}
              />
              {line.drm_free && <span className="badge">DRM-free</span>}
              <button
                type="button"
                className="danger"
                disabled={actions.pending}
                onClick={() => {
                  actions.removeWantLine(line);
                }}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
      <AddLine
        noun="want line"
        platforms={platforms}
        pending={actions.pending}
        onAdd={actions.addWantLine}
      />
      <p className="muted hint">
        For either format, add two lines. Every line is listed on the{' '}
        <Link to="/wanted">Wanted</Link> page.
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
