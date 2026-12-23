// The Platforms settings page (stage 31): platforms, formats, stores (DRM-free) and hardware
// (owned / wanted). A PLATFORM in use can't be deleted (the server answers 409).
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router';

import {
  apiRequest,
  type CopyFormat,
  type HardwareState,
  type Medium,
  type PlatformIn,
  type PlatformKind,
  type PlatformOut,
  type PlatformPatch,
} from '../../shared/api/client.ts';
import {
  LIBRARY_DATA_KEYS,
  PLATFORMS_KEY,
  refreshLibraryData,
} from '../../shared/api/queryKeys.ts';
import { FORMAT_LABELS, MEDIUM_CHIPS } from '../library/index.ts';
import {
  KIND_HEADINGS,
  KIND_LABELS,
  KIND_ORDER,
  deleteBlockedReason,
  groupByKind,
  hasFormat,
  toggleMedium,
  usageText,
} from './platformsList.ts';
import './settings.css';

const MEDIA: readonly { medium: Medium; label: string }[] = MEDIUM_CHIPS.flatMap((chip) =>
  chip.key === 'all' ? [] : [{ medium: chip.key, label: chip.label }],
);
const HARDWARE_STATES: readonly HardwareState[] = ['owned', 'wanted'];
const FORMATS: readonly CopyFormat[] = ['physical', 'digital'];

function usePlatformList() {
  return useQuery({
    queryKey: [...PLATFORMS_KEY],
    queryFn: ({ signal }) => apiRequest('get', '/api/platforms', { signal }),
  });
}

/** A PLATFORM write: names and formats show in entries, the library and Wanted, so all refetch. */
function usePlatformWrite() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (task: () => Promise<unknown>) => task(),
    onSettled: () => refreshLibraryData(client, [PLATFORMS_KEY, ...LIBRARY_DATA_KEYS]),
  });
}

function NameInput({
  platform,
  onRename,
}: {
  platform: PlatformOut;
  onRename: (name: string) => void;
}) {
  const [draft, setDraft] = useState(platform.name);
  const commit = () => {
    const name = draft.trim();
    if (name === '' || name === platform.name) {
      setDraft(platform.name);
    } else {
      onRename(name);
    }
  };
  return (
    <input
      aria-label={`Name of ${platform.name}`}
      value={draft}
      maxLength={80}
      onChange={(event) => {
        setDraft(event.target.value);
      }}
      onBlur={commit}
      onKeyDown={(event) => {
        if (event.key === 'Enter') {
          commit();
        }
      }}
    />
  );
}

function FormatSelect({
  label,
  value,
  disabled,
  onChange,
}: {
  label: string;
  value: CopyFormat;
  disabled: boolean;
  onChange: (format: CopyFormat) => void;
}) {
  return (
    <select
      aria-label={label}
      value={value}
      disabled={disabled}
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

function PlatformRow({
  platform,
  pending,
  patch,
  remove,
}: {
  platform: PlatformOut;
  pending: boolean;
  patch: (body: PlatformPatch) => void;
  remove: () => void;
}) {
  const blocked = deleteBlockedReason(platform);
  const name = platform.name;
  return (
    <tr>
      <td>
        <NameInput
          key={name}
          platform={platform}
          onRename={(next) => {
            patch({ name: next });
          }}
        />
      </td>
      <td>
        <select
          aria-label={`Kind of ${name}`}
          value={platform.kind}
          disabled={pending}
          onChange={(event) => {
            const kind = event.target.value as PlatformKind;
            // A platform or format always implies a format: keep the current one, or physical.
            patch(hasFormat(kind) ? { kind, format: platform.format ?? 'physical' } : { kind });
          }}
        >
          {KIND_ORDER.map((kind) => (
            <option key={kind} value={kind}>
              {KIND_LABELS[kind]}
            </option>
          ))}
        </select>
      </td>
      <td>
        <fieldset className="media-picks" aria-label={`Media of ${name}`}>
          {MEDIA.map(({ medium, label }) => (
            <label key={medium}>
              <input
                type="checkbox"
                checked={platform.media.includes(medium)}
                disabled={pending}
                onChange={() => {
                  patch(toggleMedium(platform, medium));
                }}
              />
              {label}
            </label>
          ))}
          {platform.media.length === 0 && <span className="muted">any</span>}
        </fieldset>
      </td>
      <td>
        {hasFormat(platform.kind) ? (
          <FormatSelect
            label={`Format of ${name}`}
            value={platform.format ?? 'physical'}
            disabled={pending || platform.kind === 'store'}
            onChange={(format) => {
              patch({ format });
            }}
          />
        ) : (
          <span className="muted">—</span>
        )}
      </td>
      <td>
        {platform.kind === 'store' && (
          <label className="inline-check">
            <input
              type="checkbox"
              checked={platform.drm_free}
              disabled={pending}
              onChange={(event) => {
                patch({ drm_free: event.target.checked });
              }}
            />
            DRM-free
          </label>
        )}
        {platform.kind === 'hardware' && (
          <select
            aria-label={`State of ${name}`}
            value={platform.hardware_state ?? 'owned'}
            disabled={pending}
            onChange={(event) => {
              patch({ hardware_state: event.target.value as HardwareState });
            }}
          >
            {HARDWARE_STATES.map((state) => (
              <option key={state} value={state}>
                {state === 'owned' ? 'Owned' : 'Wanted'}
              </option>
            ))}
          </select>
        )}
      </td>
      <td className="muted">{usageText(platform)}</td>
      <td>
        <button
          type="button"
          className="danger"
          disabled={pending || blocked !== null}
          title={blocked ?? undefined}
          onClick={remove}
        >
          Delete
        </button>
      </td>
    </tr>
  );
}

function AddPlatform({ pending, add }: { pending: boolean; add: (body: PlatformIn) => void }) {
  const [name, setName] = useState('');
  const [kind, setKind] = useState<PlatformKind>('platform');
  const [format, setFormat] = useState<CopyFormat>('physical');
  return (
    <form
      className="add-platform"
      aria-label="Add a platform"
      onSubmit={(event) => {
        event.preventDefault();
        if (name.trim() !== '') {
          add({ name: name.trim(), kind, media: [], format, drm_free: false });
          setName('');
        }
      }}
    >
      <input
        aria-label="New platform name"
        placeholder="Name (e.g. PS5, GOG, DualSense)"
        value={name}
        maxLength={80}
        onChange={(event) => {
          setName(event.target.value);
        }}
      />
      <select
        aria-label="New platform kind"
        value={kind}
        onChange={(event) => {
          setKind(event.target.value as PlatformKind);
        }}
      >
        {KIND_ORDER.map((k) => (
          <option key={k} value={k}>
            {KIND_LABELS[k]}
          </option>
        ))}
      </select>
      {hasFormat(kind) && (
        <FormatSelect
          label="New platform format"
          value={kind === 'store' ? 'digital' : format}
          disabled={kind === 'store'}
          onChange={setFormat}
        />
      )}
      <button type="submit" disabled={pending || name.trim() === ''}>
        Add
      </button>
    </form>
  );
}

export function PlatformsPage() {
  const platforms = usePlatformList();
  const write = usePlatformWrite();
  const pending = write.isPending;
  const patch = (platform: PlatformOut) => (body: PlatformPatch) => {
    write.mutate(() =>
      apiRequest('patch', '/api/platforms/{platform_id}', {
        params: { platform_id: platform.id },
        body,
      }),
    );
  };
  return (
    <section className="page settings-page platforms-page">
      <p>
        <Link to="/settings">← Settings</Link>
      </p>
      <h1>Platforms</h1>
      <p className="muted hint">
        Where copies, sessions and want lines live. Media decide which entries can pick a platform
        (none ticked = any). Every platform implies physical or digital (a 3DS copy is a cartridge,
        a digital PC game is on a store); stores are always digital. Either is the want-only
        &quot;any platform&quot; choice. A platform in use can't be deleted: move its copies,
        sessions and want lines first.
      </p>
      <AddPlatform
        pending={pending}
        add={(body) => {
          write.mutate(() => apiRequest('post', '/api/platforms', { body }));
        }}
      />
      {write.error && (
        <p role="alert" className="error">
          {write.error.message}{' '}
          <button
            type="button"
            onClick={() => {
              write.reset();
            }}
          >
            Dismiss
          </button>
        </p>
      )}
      {platforms.isPending && <p className="muted">Loading…</p>}
      {platforms.isError && (
        <p role="alert" className="error">
          Couldn't load the platforms: {platforms.error.message}
        </p>
      )}
      {platforms.data &&
        groupByKind(platforms.data).map((group) => (
          <section key={group.kind} aria-labelledby={`platforms-${group.kind}`}>
            <h2 id={`platforms-${group.kind}`}>{KIND_HEADINGS[group.kind]}</h2>
            <table className="platform-table">
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Media</th>
                  <th scope="col">Format</th>
                  <th scope="col">{group.kind === 'hardware' ? 'State' : ''}</th>
                  <th scope="col">Used by</th>
                  <th scope="col">
                    <span className="visually-hidden">Delete</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {group.items.map((platform) => (
                  <PlatformRow
                    key={platform.id}
                    platform={platform}
                    pending={pending}
                    patch={patch(platform)}
                    remove={() => {
                      write.mutate(() =>
                        apiRequest('delete', '/api/platforms/{platform_id}', {
                          params: { platform_id: platform.id },
                        }),
                      );
                    }}
                  />
                ))}
              </tbody>
            </table>
          </section>
        ))}
    </section>
  );
}
