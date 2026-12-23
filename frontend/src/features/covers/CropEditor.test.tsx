import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { CropEditor } from './CropEditor.tsx';

function renderEditor() {
  const onCrop = vi.fn();
  const onCancel = vi.fn();
  render(
    <CropEditor
      src="/api/covers/c-1/original"
      width={1920}
      height={1080}
      ratio={4 / 3}
      onCrop={onCrop}
      onCancel={onCancel}
    />,
  );
  return { onCrop, onCancel };
}

describe('CropEditor', () => {
  it('starts centred and sends the box in original pixels', () => {
    const { onCrop } = renderEditor();

    expect(screen.getByTestId('crop-readout')).toHaveTextContent('240, 0 → 1680, 1080');
    fireEvent.click(screen.getByRole('button', { name: 'Crop' }));

    expect(onCrop).toHaveBeenCalledWith([240, 0, 1680, 1080]);
  });

  it('nudges with the arrow keys, clamped to the image', () => {
    const { onCrop } = renderEditor();
    const box = screen.getByRole('group', { name: 'Crop area' });

    fireEvent.keyDown(box, { key: 'ArrowLeft' });
    expect(screen.getByTestId('crop-readout')).toHaveTextContent('221, 0 → 1661, 1080');
    fireEvent.keyDown(box, { key: 'ArrowRight', shiftKey: true });
    fireEvent.keyDown(box, { key: 'ArrowRight', shiftKey: true });
    fireEvent.keyDown(box, { key: 'ArrowDown' });
    fireEvent.click(screen.getByRole('button', { name: 'Crop' }));

    expect(onCrop).toHaveBeenCalledWith([480, 0, 1920, 1080]);
  });

  it('drags the box (scale 1 before the image is measured)', () => {
    const { onCrop } = renderEditor();
    const box = screen.getByRole('group', { name: 'Crop area' });

    fireEvent.pointerDown(box, { pointerId: 1, clientX: 100, clientY: 100 });
    fireEvent.pointerMove(box, { pointerId: 1, clientX: 40, clientY: 100 });
    fireEvent.pointerUp(box, { pointerId: 1 });
    fireEvent.pointerMove(box, { pointerId: 1, clientX: 0, clientY: 100 });
    fireEvent.click(screen.getByRole('button', { name: 'Crop' }));

    expect(onCrop).toHaveBeenCalledWith([180, 0, 1620, 1080]);
  });

  it('zooms out past the image to pad the cover (round 4, K.3)', () => {
    const { onCrop } = renderEditor();

    fireEvent.change(screen.getByRole('slider', { name: 'Zoom' }), { target: { value: '50' } });
    expect(screen.getByTestId('crop-zoom')).toHaveTextContent('50 %');
    fireEvent.click(screen.getByRole('button', { name: 'Crop' }));

    expect(onCrop).toHaveBeenCalledWith([-480, -540, 2400, 1620]);
  });

  it('cancels on Escape or Cancel', () => {
    const { onCancel } = renderEditor();

    fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));

    expect(onCancel).toHaveBeenCalledTimes(2);
  });
});
