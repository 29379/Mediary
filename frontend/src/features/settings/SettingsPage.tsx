import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';

import { apiGet, apiRequest, type Preferences, type TitleFirst } from '../../shared/api/client.ts';
import { allCredits } from '../entry/credits.ts';
import { DataSafety } from './DataSafety.tsx';
import { HofCapsForm } from './HofCapsForm.tsx';
import { ProtectionSettings } from './ProtectionSettings.tsx';
import './settings.css';

const SETTINGS_KEY = ['settings'] as const;

const TITLE_CHOICES: readonly { value: TitleFirst; label: string }[] = [
  { value: 'original', label: 'Original title' },
  { value: 'polish', label: 'Polish title (when there is one)' },
];

function useSettings() {
  return useQuery({
    queryKey: [...SETTINGS_KEY],
    queryFn: ({ signal }) => apiGet('/api/settings', undefined, signal),
  });
}

/** Save the whole settings document. Titles change everywhere, so every query refetches. */
function useSaveSettings() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Preferences) => apiRequest('put', '/api/settings', { body }),
    onSuccess: async (saved) => {
      client.setQueryData([...SETTINGS_KEY], saved);
      await client.invalidateQueries({
        predicate: (query) => query.queryKey[0] !== SETTINGS_KEY[0],
      });
    },
  });
}

/** The attribution the SOURCE terms ask for (README §7); there is no About page. */
function Credits() {
  return (
    <section aria-labelledby="settings-credits">
      <h2 id="settings-credits">Credits</h2>
      <ul className="credit-list">
        {allCredits().map((credit) => (
          <li key={credit.source}>
            <a href={credit.url} target="_blank" rel="noreferrer noopener">
              {credit.text}
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Settings (README §11): which title is shown first and sorted by, the HALL OF FAME caps, the
 * Platforms page, data safety, credits. */
export function SettingsPage() {
  const settings = useSettings();
  const save = useSaveSettings();
  return (
    <section className="page settings-page">
      <h1>Settings</h1>
      {settings.isPending && <p className="muted">Loading…</p>}
      {settings.isError && (
        <p role="alert" className="error">
          Couldn't load the settings: {settings.error.message}
        </p>
      )}
      {settings.data && (
        <label>
          Title shown first
          <select
            value={settings.data.title_first}
            disabled={save.isPending}
            onChange={(event) => {
              save.mutate({ ...settings.data, title_first: event.target.value as TitleFirst });
            }}
          >
            {TITLE_CHOICES.map((choice) => (
              <option key={choice.value} value={choice.value}>
                {choice.label}
              </option>
            ))}
          </select>
          <span className="muted hint">Also the title the library sorts by.</span>
        </label>
      )}
      {save.isSuccess && <p role="status">Saved.</p>}
      {save.error && (
        <p role="alert" className="error">
          {save.error.message}
        </p>
      )}
      {settings.data && (
        <HofCapsForm
          key={JSON.stringify(settings.data.hof_caps)}
          settings={settings.data}
          pending={save.isPending}
          onSave={(body) => {
            save.mutate(body);
          }}
        />
      )}
      {settings.data && (
        <ProtectionSettings
          settings={settings.data}
          pending={save.isPending}
          onSave={(body) => {
            save.mutate(body);
          }}
        />
      )}
      <section aria-labelledby="settings-platforms">
        <h2 id="settings-platforms">Platforms</h2>
        <p>
          <Link to="/settings/platforms">Edit platforms, formats, stores and hardware →</Link>
        </p>
      </section>
      <DataSafety />
      <Credits />
    </section>
  );
}
