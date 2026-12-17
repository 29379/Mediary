import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from 'react';

import { centerBox, dragBox, fitScale, nudgeBox, toDisplay, type Box } from './cropBox.ts';

/** Share of the window height the image may take. */
const MAX_HEIGHT_SHARE = 0.65;

interface Drag {
  readonly pointerId: number;
  readonly x: number;
  readonly y: number;
  readonly start: Box;
}

export interface CropEditorProps {
  /** The stored original's URL. */
  readonly src: string;
  /** Original size in pixels (after EXIF orientation). */
  readonly width: number;
  readonly height: number;
  /** Target ratio, width ÷ height. */
  readonly ratio: number;
  readonly pending?: boolean;
  readonly onCrop: (box: Box) => void;
  readonly onCancel: () => void;
}

/**
 * Manual crop (README §8, modelled on the tkinter tool): a fixed-ratio box over the original,
 * centred at the start, dragged (clamped to the image) or nudged with the arrow keys.
 */
export function CropEditor({
  src,
  width,
  height,
  ratio,
  pending = false,
  onCrop,
  onCancel,
}: CropEditorProps) {
  const [box, setBox] = useState<Box>(() => centerBox(width, height, ratio));
  const [available, setAvailable] = useState({ width: 0, height: 0 });
  const frame = useRef<HTMLDivElement | null>(null);
  const drag = useRef<Drag | null>(null);

  const measure = useCallback(() => {
    const node = frame.current;
    if (node) {
      setAvailable({
        width: node.clientWidth,
        height: Math.round(window.innerHeight * MAX_HEIGHT_SHARE),
      });
    }
  }, []);
  const frameRef = useCallback(
    (node: HTMLDivElement | null) => {
      frame.current = node;
      measure();
    },
    [measure],
  );
  useEffect(() => {
    window.addEventListener('resize', measure);
    return () => {
      window.removeEventListener('resize', measure);
    };
  }, [measure]);

  const scale = fitScale(available.width, available.height, width, height);
  const rect = toDisplay(box, scale);

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture?.(event.pointerId);
    drag.current = { pointerId: event.pointerId, x: event.clientX, y: event.clientY, start: box };
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (current?.pointerId === event.pointerId) {
      setBox(
        dragBox(
          current.start,
          event.clientX - current.x,
          event.clientY - current.y,
          scale,
          width,
          height,
        ),
      );
    }
  };
  const endDrag = () => {
    drag.current = null;
  };
  const onBoxKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const next = nudgeBox(box, event.key, event.shiftKey, width, height);
    if (next) {
      event.preventDefault();
      setBox(next);
    }
  };

  const [left, top, right, bottom] = box;
  return (
    <div className="crop-backdrop">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="crop-title"
        className="crop-dialog covers-ui"
        onKeyDown={(event) => {
          if (event.key === 'Escape') {
            onCancel();
          }
        }}
      >
        <h2 id="crop-title">Crop the cover</h2>
        <p className="hint muted">
          Drag the box, or focus it and use the arrow keys (Shift for bigger steps).
        </p>
        <div className="crop-frame" ref={frameRef}>
          <div
            className="crop-stage"
            style={{
              width: Math.round(width * scale),
              height: Math.round(height * scale),
            }}
          >
            <img src={src} alt="Original image" draggable={false} onLoad={measure} />
            <div
              className="crop-box"
              role="group"
              aria-label="Crop area"
              aria-roledescription="crop box"
              tabIndex={0}
              style={rect}
              onPointerDown={onPointerDown}
              onPointerMove={onPointerMove}
              onPointerUp={endDrag}
              onPointerCancel={endDrag}
              onKeyDown={onBoxKey}
            />
          </div>
        </div>
        <p className="muted crop-readout" data-testid="crop-readout">
          {`${String(left)}, ${String(top)} → ${String(right)}, ${String(bottom)}`} (
          {String(right - left)} × {String(bottom - top)} of {String(width)} × {String(height)})
        </p>
        <div className="form-actions">
          <button
            type="button"
            className="primary"
            disabled={pending}
            onClick={() => {
              onCrop(box);
            }}
          >
            Crop
          </button>
          <button type="button" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
