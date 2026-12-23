import { describe, expect, it } from 'vitest';

import { PLATFORMS } from '../entry/__fixtures__/entry.ts';
import { NO_FILTERS, filterPlatforms, wantedHardware, wantedQuery } from './wantedFilters.ts';

describe('wanted filters (stage 31)', () => {
  it('turns the filters into the query, leaving unset ones out', () => {
    expect(wantedQuery(NO_FILTERS)).toEqual({
      medium: null,
      platform_id: null,
      format: null,
      drm_free: null,
      sort: 'priority',
    });
    expect(wantedQuery({ ...NO_FILTERS, drm: 'drm_free' }).drm_free).toBe(true);
    expect(wantedQuery({ ...NO_FILTERS, drm: 'drm' }).drm_free).toBe(false);
  });

  it('offers no hardware as a want-line platform, and lists wanted hardware', () => {
    expect(filterPlatforms(PLATFORMS).map((p) => p.name)).not.toContain('DualSense');
    expect(wantedHardware(PLATFORMS)).toEqual([]); // the fixture's DualSense is owned
  });
});
