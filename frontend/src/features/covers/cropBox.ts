// Crop-box maths for the manual crop (ported from local_files/cover_cropper/resizer.py).
// Boxes are [left, top, right, bottom] in original pixels (after EXIF orientation).

export type Box = readonly [number, number, number, number];

export interface DisplayRect {
  readonly left: number;
  readonly top: number;
  readonly width: number;
  readonly height: number;
}

export function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

/** The largest box of `ratio` (width ÷ height) centred in a `width` × `height` image. */
export function centerBox(width: number, height: number, ratio: number): Box {
  let cropWidth: number;
  let cropHeight: number;
  if (width / height > ratio) {
    cropHeight = height;
    cropWidth = Math.round(height * ratio);
  } else {
    cropWidth = width;
    cropHeight = Math.round(width / ratio);
  }
  const left = Math.floor((width - cropWidth) / 2);
  const top = Math.floor((height - cropHeight) / 2);
  return [left, top, left + cropWidth, top + cropHeight];
}

/** Scale that fits an image into the available area (never 0). */
export function fitScale(
  availableWidth: number,
  availableHeight: number,
  imageWidth: number,
  imageHeight: number,
): number {
  const scale = Math.min(availableWidth / imageWidth, availableHeight / imageHeight);
  return Number.isFinite(scale) && scale > 0 ? scale : 1;
}

/** The box in display pixels at `scale`. */
export function toDisplay(box: Box, scale: number): DisplayRect {
  const [left, top, right, bottom] = box;
  const x = Math.round(left * scale);
  const y = Math.round(top * scale);
  return {
    left: x,
    top: y,
    width: Math.round(right * scale) - x,
    height: Math.round(bottom * scale) - y,
  };
}

/** Move `box` by original-pixel deltas; it keeps its size and stays inside the image. */
export function shiftBox(box: Box, dx: number, dy: number, width: number, height: number): Box {
  const [left, top, right, bottom] = box;
  const cropWidth = right - left;
  const cropHeight = bottom - top;
  const newLeft = cropWidth < width ? clamp(left + dx, 0, width - cropWidth) : left;
  const newTop = cropHeight < height ? clamp(top + dy, 0, height - cropHeight) : top;
  return [newLeft, newTop, newLeft + cropWidth, newTop + cropHeight];
}

/** A drag of (dx, dy) display pixels from the box where the drag started. */
export function dragBox(
  start: Box,
  dxDisplay: number,
  dyDisplay: number,
  scale: number,
  width: number,
  height: number,
): Box {
  return shiftBox(
    start,
    Math.round(dxDisplay / scale),
    Math.round(dyDisplay / scale),
    width,
    height,
  );
}

/** Keyboard nudge: 1 % of the image's long side (at least 1 px), ×10 with Shift. */
export function nudgeStep(width: number, height: number, large: boolean): number {
  const step = Math.max(1, Math.round(Math.max(width, height) / 100));
  return large ? step * 10 : step;
}

const ARROWS: Record<string, readonly [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

/** The box after an arrow key, or null for any other key. */
export function nudgeBox(
  box: Box,
  key: string,
  large: boolean,
  width: number,
  height: number,
): Box | null {
  const direction = ARROWS[key];
  if (!direction) {
    return null;
  }
  const step = nudgeStep(width, height, large);
  return shiftBox(box, direction[0] * step, direction[1] * step, width, height);
}
