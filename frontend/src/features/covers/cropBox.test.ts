import { describe, expect, it } from 'vitest';

import {
  ZOOM_MAX,
  centerBox,
  clamp,
  dragBox,
  fitScale,
  nudgeBox,
  nudgeStep,
  shiftBox,
  stageArea,
  toDisplay,
  zoomBox,
  type Box,
} from './cropBox.ts';

describe('centerBox', () => {
  it('spans the full height of a wide image and centres horizontally', () => {
    // 1920×1080 → 4:3 = 1440×1080, left (1920 − 1440) / 2.
    expect(centerBox(1920, 1080, 4 / 3)).toEqual([240, 0, 1680, 1080]);
  });

  it('spans the full width of a tall image and centres vertically', () => {
    expect(centerBox(600, 900, 4 / 3)).toEqual([0, 225, 600, 675]);
  });

  it('keeps an image that already has the ratio', () => {
    expect(centerBox(960, 720, 4 / 3)).toEqual([0, 0, 960, 720]);
  });

  it('floors an odd margin like the Python tool', () => {
    // 1001×750 → 1000×750, margin 1 → left 0.
    expect(centerBox(1001, 750, 4 / 3)).toEqual([0, 0, 1000, 750]);
  });
});

describe('scale mapping', () => {
  it('fits by the tighter side', () => {
    expect(fitScale(800, 600, 1920, 1080)).toBeCloseTo(800 / 1920);
    expect(fitScale(800, 300, 1920, 1080)).toBeCloseTo(300 / 1080);
  });

  it('never returns 0 (an unmeasured container)', () => {
    expect(fitScale(0, 0, 1920, 1080)).toBe(1);
  });

  it('maps a box to display pixels', () => {
    expect(toDisplay([240, 0, 1680, 1080], 0.5)).toEqual({
      left: 120,
      top: 0,
      width: 720,
      height: 540,
    });
  });
});

describe('moving the box', () => {
  const box: Box = [240, 0, 1680, 1080];

  it('converts a drag from display to original pixels', () => {
    // 50 display px at scale 0.5 → 100 original px; the full-height box can't move vertically.
    expect(dragBox(box, 50, 80, 0.5, 1920, 1080)).toEqual([340, 0, 1780, 1080]);
  });

  it('clamps at the image edges', () => {
    expect(dragBox(box, 1000, 0, 0.5, 1920, 1080)).toEqual([480, 0, 1920, 1080]);
    expect(dragBox(box, -1000, 0, 0.5, 1920, 1080)).toEqual([0, 0, 1440, 1080]);
  });

  it('moves along the free axis of a tall image', () => {
    expect(shiftBox([0, 225, 600, 675], 30, -500, 600, 900)).toEqual([0, 0, 600, 450]);
  });

  it('clamp', () => {
    expect(clamp(5, 0, 3)).toBe(3);
    expect(clamp(-1, 0, 3)).toBe(0);
    expect(clamp(2, 0, 3)).toBe(2);
  });
});

describe('zoom (round 4, K.3)', () => {
  it('shrinks the box when zooming in, keeping its centre', () => {
    expect(zoomBox([240, 0, 1680, 1080], 2, 1920, 1080, 4 / 3)).toEqual([600, 270, 1320, 810]);
  });

  it('grows the box past the image when zooming out, still covering it', () => {
    const out = zoomBox([240, 0, 1680, 1080], 0.5, 1920, 1080, 4 / 3);
    expect(out).toEqual([-480, -540, 2400, 1620]);
    // A padded box moves, but never off the image: the image stays inside it.
    expect(shiftBox(out, 5000, -5000, 1920, 1080)).toEqual([0, -1080, 2880, 1080]);
  });

  it('keeps the zoom within its limits', () => {
    const smallest = zoomBox([240, 0, 1680, 1080], 100, 1920, 1080, 4 / 3);
    expect(smallest[2] - smallest[0]).toBe(1440 / ZOOM_MAX);
    const largest = zoomBox([240, 0, 1680, 1080], 0.01, 1920, 1080, 4 / 3);
    expect(largest[2] - largest[0]).toBe(1440 * 3);
  });

  it('sizes the stage to the image and the box together', () => {
    expect(stageArea([240, 0, 1680, 1080], 1920, 1080)).toEqual({
      offsetX: 0,
      offsetY: 0,
      width: 1920,
      height: 1080,
    });
    expect(stageArea([-480, -540, 2400, 1620], 1920, 1080)).toEqual({
      offsetX: 480,
      offsetY: 540,
      width: 2880,
      height: 2160,
    });
  });
});

describe('keyboard nudges', () => {
  it('steps 1 % of the long side, ×10 with Shift', () => {
    expect(nudgeStep(1920, 1080, false)).toBe(19);
    expect(nudgeStep(1920, 1080, true)).toBe(190);
    expect(nudgeStep(40, 30, false)).toBe(1);
  });

  it('moves on arrows only, clamped', () => {
    const box: Box = [240, 0, 1680, 1080];
    expect(nudgeBox(box, 'ArrowRight', false, 1920, 1080)).toEqual([259, 0, 1699, 1080]);
    expect(nudgeBox(box, 'ArrowLeft', true, 1920, 1080)).toEqual([50, 0, 1490, 1080]);
    expect(nudgeBox([50, 0, 1490, 1080], 'ArrowLeft', true, 1920, 1080)).toEqual([
      0, 0, 1440, 1080,
    ]);
    expect(nudgeBox(box, 'Enter', false, 1920, 1080)).toBeNull();
  });
});
