import { useState } from 'react';

import type { CopyFormat, CopyOut, EntryOut, PlatformOut, Want } from '../../shared/api/client.ts';
import { creditsFor } from './credits.ts';
import { impliedFormat } from './platforms.ts';
import { EnrichPanel, ExternalIdsEditor, WorkMetadata } from './WorkEditor.tsx';

export interface DetailsActions {
  readonly setWant: (want: Want) => void;
  readonly addCopy: (platformId: string, format: CopyFormat) => void;
  readonly updateCopy: (
    copy: CopyOut,
    changes: { platformId?: string; format?: CopyFormat },
  ) => void;
  readonly removeCopy: (copy: CopyOut) => void;
  readonly pending: boolean;
}

const FORMATS: readonly CopyFormat[] = ['physical', 'digital'];
const FORMAT_LABELS: Record<CopyFormat, string> = { physical: 'Physical', digital: 'Digital' };
const WANTS: readonly Want[] = ['no', 'either', 'physical', 'digital'];
const WANT_LABELS: Record<Want, string> = {
  no: 'No',
  either: 'Either',
  physical: 'Physical',
  digital: 'Digital',
};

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

function AddCopy({
  platforms,
  actions,
}: {
  platforms: readonly PlatformOut[];
  actions: DetailsActions;
}) {
  const [platformId, setPlatformId] = useState(platforms[0]?.id ?? '');
  const [format, setFormat] = useState<CopyFormat>('digital');
  if (platforms.length === 0) {
    return <p className="muted">No platforms to choose from.</p>;
  }
  return (
    <form
      className="add-copy"
      aria-label="Add a copy"
      onSubmit={(event) => {
        event.preventDefault();
        actions.addCopy(platformId, impliedFormat(platforms, platformId) ?? format);
      }}
    >
      <PlatformSelect
        label="New copy platform"
        value={platformId}
        platforms={platforms}
        onChange={setPlatformId}
      />
      <FormatSelect
        label="New copy format"
        value={format}
        implied={impliedFormat(platforms, platformId)}
        onChange={setFormat}
      />
      <button type="submit" disabled={actions.pending || platformId === ''}>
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
      <AddCopy platforms={platforms} actions={actions} />
      <label className="want-field">
        Want
        <select
          value={entry.want}
          disabled={actions.pending}
          onChange={(event) => {
            actions.setWant(event.target.value as Want);
          }}
        >
          {WANTS.map((want) => (
            <option key={want} value={want}>
              {WANT_LABELS[want]}
            </option>
          ))}
        </select>
      </label>
      {entry.copies.length > 0 && entry.want !== 'no' && (
        <p className="muted hint">You own a copy; Want only matters for entries you don't own.</p>
      )}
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
    </div>
  );
}
