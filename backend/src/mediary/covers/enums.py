"""Cover enums."""

import enum


class CropMethod(enum.StrEnum):
    """How a COVER's crop box was chosen."""

    NONE = "none"  # the source already had the target ratio: resized only
    FACE = "face"  # face boxes (plus saliency) chose the window
    SALIENCY = "saliency"  # the spectral-residual saliency map chose the window
    ENTROPY = "entropy"  # fallback: the window with the most detail
    MANUAL = "manual"  # set by hand (or imported as already cropped)
