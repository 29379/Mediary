"""Deterministic auto-crop: the window of the target ratio that keeps the subject (README §8).

Every function here is pure (no files, no database). Boxes are (left, top, right, bottom) in the
original image's pixels, right / bottom exclusive, as Pillow's `Image.crop` takes them.

The window always spans the whole of one side, so choosing it means choosing one offset along the
other side. Faces (Haar cascade) and a spectral-residual saliency map are summed into a 1-D profile
along that side and the window with the largest share wins; when there is no face and the saliency
is too weak, the window with the most detail (grey-level entropy) is taken instead.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from mediary.covers.enums import CropMethod
from mediary.covers.settings import AutocropSettings, load_cover_settings

type Box = tuple[int, int, int, int]
type Ratio = tuple[int, int]
type FloatArray = NDArray[np.float64]
type GrayImage = NDArray[np.uint8]
# Finds faces in a greyscale image; returns boxes in that image's pixels.
type FaceDetector = Callable[[GrayImage], Sequence[Box]]


@dataclass(frozen=True)
class CropDecision:
    box: Box
    method: CropMethod
    # 0-1: how clearly the chosen window holds the subject (1 = no crop needed).
    confidence: float
    # Fraction of the image area the crop discards (0 = nothing).
    ratio_change: float
    # COVERS TO CHECK: low confidence or a large ratio change.
    needs_check: bool


def clamp(value: int, min_value: int, max_value: int) -> int:
    return max(min_value, min(max_value, value))


def centre_box(width: int, height: int, ratio: float) -> Box:
    """The largest box of `ratio` (width / height) centred in a width x height image."""
    if width / height > ratio:
        crop_height = height
        crop_width = min(width, round(height * ratio))
    else:
        crop_width = width
        crop_height = min(height, round(width / ratio))
    left = (width - crop_width) // 2
    top = (height - crop_height) // 2
    return left, top, left + crop_width, top + crop_height


def clamp_box(box: Box, width: int, height: int) -> Box:
    """Move `box` inside the image, keeping its size (shrunk only if larger than the image)."""
    left, top, right, bottom = box
    box_width = min(right - left, width)
    box_height = min(bottom - top, height)
    left = clamp(left, 0, width - box_width)
    top = clamp(top, 0, height - box_height)
    return left, top, left + box_width, top + box_height


def ratio_matches(width: int, height: int, ratio: float, tolerance: float) -> bool:
    return abs(width / height - ratio) <= ratio * tolerance


def decide_crop(
    image: Image.Image,
    ratio: Ratio,
    settings: AutocropSettings | None = None,
    detect_faces: FaceDetector | None = None,
) -> CropDecision:
    """Choose the crop box of `ratio` (e.g. (4, 3)) for `image`."""
    settings = settings or load_cover_settings().autocrop
    width, height = image.size
    target = ratio[0] / ratio[1]
    if ratio_matches(width, height, target, settings.ratio_tolerance):
        return CropDecision((0, 0, width, height), CropMethod.NONE, 1.0, 0.0, False)

    left, top, right, bottom = centre_box(width, height, target)
    horizontal = right - left < width  # the window slides left / right
    window_full = (right - left) if horizontal else (bottom - top)
    ratio_change = 1 - (right - left) * (bottom - top) / (width * height)

    rgb, scale = _analysis_copy(image, settings.analysis_max_side)
    gray: GrayImage = np.asarray(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), dtype=np.uint8)
    length = gray.shape[1] if horizontal else gray.shape[0]
    window = clamp(round(window_full * scale), 1, length)

    saliency = _normalised(_saliency_map(rgb, settings.min_saliency_range))
    detector = detect_faces or haar_face_detector(settings)
    faces = list(detector(gray))
    if faces:
        face_mask = _normalised(_face_mask(gray.shape, faces))
        weights = saliency + settings.face_weight * face_mask
        offset = best_offset(_profile(weights, horizontal), window)
        confidence = window_share(_profile(face_mask, horizontal), offset, window)
        method = CropMethod.FACE
    else:
        profile = _profile(saliency, horizontal)
        offset = best_offset(profile, window)
        confidence = concentration(profile, offset, window)
        method = CropMethod.SALIENCY
        if confidence < settings.min_saliency_confidence:
            offset, confidence = entropy_window(gray, window, horizontal, settings.entropy_steps)
            method = CropMethod.ENTROPY

    shift = _full_offset(offset, length - window, (width if horizontal else height) - window_full)
    box = (
        (shift, 0, shift + window_full, height)
        if horizontal
        else (0, shift, width, shift + window_full)
    )
    needs_check = (
        confidence < settings.check_below_confidence
        or ratio_change > settings.check_above_ratio_change
    )
    return CropDecision(box, method, round(confidence, 4), round(ratio_change, 4), needs_check)


def _full_offset(offset: int, room: int, full_room: int) -> int:
    """Map a window offset from the analysis copy to the original.

    Both ends and the centre map exactly (rounding would otherwise shift them by a pixel);
    other positions map proportionally.
    """
    if room <= 0 or offset <= 0:
        return 0
    if offset >= room:
        return full_room
    if offset == room // 2:
        return full_room // 2
    return clamp(round(offset / room * full_room), 0, full_room)


def best_offset(profile: FloatArray, window: int) -> int:
    """The start of the `window`-long run with the largest sum; ties go to the most central."""
    sums = window_sums(profile, window)
    centre = (len(sums) - 1) / 2
    best = sums.max()
    tied = np.flatnonzero(np.isclose(sums, best, rtol=1e-9, atol=1e-12))
    return int(min(tied, key=lambda index: abs(index - centre)))


def window_sums(profile: FloatArray, window: int) -> FloatArray:
    cumulative = np.concatenate(([0.0], np.cumsum(profile)))
    return cumulative[window:] - cumulative[:-window]


def window_share(profile: FloatArray, offset: int, window: int) -> float:
    """The share of the profile's total inside the window (0 for an empty profile)."""
    total = float(profile.sum())
    if total <= 0:
        return 0.0
    return min(1.0, float(profile[offset : offset + window].sum()) / total)


def concentration(profile: FloatArray, offset: int, window: int) -> float:
    """How much more than an even spread the window holds: 0 = even, 1 = everything inside."""
    fraction = window / len(profile)
    if fraction >= 1:
        return 1.0
    share = window_share(profile, offset, window)
    return max(0.0, (share - fraction) / (1 - fraction))


def entropy_window(gray: GrayImage, window: int, horizontal: bool, steps: int) -> tuple[int, float]:
    """The window with the highest grey-level entropy, and how much it stands out (0-1)."""
    length = gray.shape[1] if horizontal else gray.shape[0]
    centre = (length - window) // 2
    offsets = sorted({centre, *(round(i) for i in np.linspace(0, length - window, steps))})
    scores = np.array(
        [
            _entropy(gray[:, o : o + window] if horizontal else gray[o : o + window, :])
            for o in offsets
        ]
    )
    best = float(scores.max())
    tied = [o for o, s in zip(offsets, scores, strict=True) if np.isclose(s, best)]
    offset = min(tied, key=lambda o: abs(o - centre))
    confidence = 0.0 if best <= 0 else (best - float(scores.mean())) / best
    return offset, confidence


@cache
def _cascade(file_name: str) -> cv2.CascadeClassifier:
    classifier = cv2.CascadeClassifier(str(cv2.data.haarcascades) + file_name)  # type: ignore[attr-defined]
    if classifier.empty():
        raise ValueError(f"face cascade not found: {file_name}")
    return classifier


def haar_face_detector(settings: AutocropSettings) -> FaceDetector:
    """OpenCV's Haar cascade with the configured parameters."""

    def detect(gray: GrayImage) -> list[Box]:
        side = max(24, round(min(gray.shape) * settings.face_min_size))
        found = _cascade(settings.face_cascade).detectMultiScale(
            gray,
            scaleFactor=settings.face_scale_factor,
            minNeighbors=settings.face_min_neighbors,
            minSize=(side, side),
        )
        return [(int(x), int(y), int(x + w), int(y + h)) for x, y, w, h in found]

    return detect


def _analysis_copy(image: Image.Image, max_side: int) -> tuple[NDArray[np.uint8], float]:
    """The image as an RGB array scaled down to `max_side`, and the scale used."""
    scale = min(1.0, max_side / max(image.size))
    small = image.convert("RGB")
    if scale < 1:
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        small = small.resize(size, Image.Resampling.BILINEAR)
    return np.asarray(small, dtype=np.uint8), scale


def _saliency_map(rgb: NDArray[np.uint8], min_range: float) -> FloatArray:
    """Spectral-residual saliency above its mean; all zeros when the map is nearly even.

    OpenCV scales the map to 0-1, so a flat image's tiny variations would look like structure.
    """
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    # The contrib saliency module has no type stubs.
    detector = cv2.saliency.StaticSaliencySpectralResidual_create()  # type: ignore[attr-defined]
    ok, raw = detector.computeSaliency(bgr)
    if not ok:
        return np.zeros(rgb.shape[:2])
    values = np.nan_to_num(np.asarray(raw, dtype=np.float64), nan=0.0, posinf=0.0, neginf=0.0)
    if float(values.max() - values.min()) < min_range:
        return np.zeros(rgb.shape[:2])
    return np.clip(values - values.mean(), 0.0, None)


def _face_mask(shape: tuple[int, ...], faces: Sequence[Box]) -> FloatArray:
    mask = np.zeros(shape[:2])
    for left, top, right, bottom in faces:
        mask[max(0, top) : max(0, bottom), max(0, left) : max(0, right)] = 1.0
    return mask


def _normalised(values: FloatArray) -> FloatArray:
    total = float(values.sum())
    return values / total if total > 0 else values


def _profile(values: FloatArray, horizontal: bool) -> FloatArray:
    """Column sums (window slides along x) or row sums (along y)."""
    return np.asarray(values.sum(axis=0 if horizontal else 1), dtype=np.float64)


def _entropy(region: GrayImage) -> float:
    histogram = np.bincount(region.ravel(), minlength=256).astype(np.float64)
    probabilities = histogram[histogram > 0] / histogram.sum()
    return float(-(probabilities * np.log2(probabilities)).sum())
