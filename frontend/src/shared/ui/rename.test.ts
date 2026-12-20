import { describe, expect, it } from 'vitest';

import { renamedTo } from './rename.ts';

describe('renamedTo', () => {
  it('trims the new name', () => {
    expect(renamedTo('Old', '  New  ')).toBe('New');
  });

  it('ignores an empty or unchanged name', () => {
    expect(renamedTo('Old', '   ')).toBeNull();
    expect(renamedTo('Old', ' Old ')).toBeNull();
  });
});
