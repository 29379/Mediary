import { afterEach, describe, expect, it } from 'vitest';

import {
  RETURN_POINT_KEY,
  backDelta,
  historyIndex,
  isDetailPage,
  readReturnPoint,
  recordReturnPoint,
} from './returnPoint.ts';

describe('returnPoint', () => {
  afterEach(() => {
    window.history.replaceState(null, '');
  });

  it('steps back only to a return point behind the current history entry', () => {
    const point = { path: '/dashboards', idx: 3 };
    expect(backDelta(point, 5)).toBe(-2);
    expect(backDelta(point, 3)).toBeNull(); // opened directly (or a new tab)
    expect(backDelta(point, null)).toBeNull();
    expect(backDelta(null, 5)).toBeNull();
  });

  it("reads React Router's history index", () => {
    expect(historyIndex()).toBeNull();
    window.history.replaceState({ usr: null, key: 'k', idx: 4 }, '');
    expect(historyIndex()).toBe(4);
    window.history.replaceState({ idx: 'x' }, '');
    expect(historyIndex()).toBeNull();
  });

  it('stores the return point and ignores anything malformed', () => {
    recordReturnPoint({ path: '/wanted', idx: 2 });
    expect(readReturnPoint()).toEqual({ path: '/wanted', idx: 2 });
    window.sessionStorage.setItem(RETURN_POINT_KEY, '{"path":"//evil","idx":1}');
    expect(readReturnPoint()).toBeNull();
    window.sessionStorage.setItem(RETURN_POINT_KEY, 'not json');
    expect(readReturnPoint()).toBeNull();
  });

  it('treats only entry pages as detail pages', () => {
    expect(isDetailPage('/entries/e-1')).toBe(true);
    expect(isDetailPage('/library/game')).toBe(false);
  });
});
