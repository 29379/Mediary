import { describe, expect, it } from 'vitest';

import type { PlatformOut } from '../../shared/api/client.ts';
import {
  draftToConfig,
  emptyDraft,
  moveWidget,
  platformsFor,
  presetWidgets,
  removeWidget,
  uniqueName,
  widgetHeading,
  withMedium,
} from './savedDashboards.ts';

const platform = (id: string, kind: PlatformOut['kind'], media: PlatformOut['media']) =>
  ({
    id,
    name: id,
    kind,
    media,
    format: null,
    drm_free: false,
    hardware_state: null,
    copies: 0,
    sessions: 0,
    want_lines: 0,
    shopping_items: 0,
  }) satisfies PlatformOut;

const PLATFORMS = [
  platform('Switch', 'platform', ['game']),
  platform('Steam', 'store', ['game']),
  platform('Blu-ray', 'format', ['film', 'tv']),
  platform('Console', 'hardware', ['game']),
  platform('Any platform', 'any', []),
];

describe('saved dashboards logic', () => {
  it('copies the preset as its 5 widgets with the preset widths', () => {
    const widgets = presetWidgets('film');
    expect(widgets.map((w) => [w.kind, w.width])).toEqual([
      ['counts', 'full'],
      ['distributions', 'half'],
      ['scatter', 'half'],
      ['hall-of-fame', 'full'],
      ['top-by-year', 'full'],
    ]);
    expect(widgets.every((w) => w.medium === 'film' && w.platform_id === null)).toBe(true);
  });

  it('moves and removes widgets without touching the input', () => {
    const list = ['a', 'b', 'c'] as const;
    expect(moveWidget(list, 0, 1)).toEqual(['b', 'a', 'c']);
    expect(moveWidget(list, 2, -1)).toEqual(['a', 'c', 'b']);
    expect(moveWidget(list, 0, -1)).toEqual(['a', 'b', 'c']);
    expect(moveWidget(list, 2, 1)).toEqual(['a', 'b', 'c']);
    expect(removeWidget(list, 1)).toEqual(['a', 'c']);
    expect(list).toEqual(['a', 'b', 'c']);
  });

  it('offers the platforms of the medium, never hardware or Either', () => {
    expect(platformsFor(PLATFORMS, 'game').map((p) => p.name)).toEqual(['Steam', 'Switch']);
    expect(platformsFor(PLATFORMS, 'tv').map((p) => p.name)).toEqual(['Blu-ray']);
  });

  it('drops a platform of another medium and builds the config', () => {
    const draft = { ...emptyDraft('game'), platformId: 'Switch', title: '  Mine ' };
    expect(withMedium(draft, 'game', PLATFORMS).platformId).toBe('Switch');
    const film = withMedium(draft, 'film', PLATFORMS);
    expect(film.platformId).toBe('');
    expect(draftToConfig(film)).toEqual({
      kind: 'counts',
      medium: 'film',
      platform_id: null,
      title: 'Mine',
      width: 'half',
    });
    expect(draftToConfig({ ...draft, title: ' ' }).title).toBeNull();
  });

  it('finds a free name and builds headings', () => {
    expect(uniqueName('Games preset', [])).toBe('Games preset');
    expect(uniqueName('Games preset', ['Games preset', 'Games preset 2'])).toBe('Games preset 3');
    const [config] = presetWidgets('game');
    if (!config) throw new Error('no preset');
    expect(widgetHeading(config, 'release', 'Games', 'Switch')).toBe(
      'Entries per release year · Games · Switch',
    );
    expect(widgetHeading({ ...config, title: 'Own' }, 'played', 'Games', null)).toBe('Own');
  });
});
