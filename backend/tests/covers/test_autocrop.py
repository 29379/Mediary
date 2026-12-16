import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from mediary.covers.autocrop import (
    Box,
    GrayImage,
    best_offset,
    centre_box,
    clamp_box,
    concentration,
    decide_crop,
    haar_face_detector,
)
from mediary.covers.enums import CropMethod
from mediary.covers.settings import load_cover_settings

GAME_RATIO = (4, 3)
SETTINGS = load_cover_settings().autocrop


def draw_face(image: Image.Image, cx: int, cy: int, size: int) -> Box:
    """A simple drawn face that OpenCV's frontal-face cascade detects; returns its bounds."""
    draw = ImageDraw.Draw(image)
    s = size
    draw.ellipse((cx - s * 0.5, cy - s * 0.65, cx + s * 0.5, cy + s * 0.65), fill=(205, 170, 150))
    for side in (-0.2, 0.2):
        ex = cx + side * s
        draw.ellipse((ex - s * 0.1, cy - s * 0.2, ex + s * 0.1, cy - s * 0.1), fill=(40, 30, 30))
        draw.rectangle(
            (ex - s * 0.14, cy - s * 0.3, ex + s * 0.14, cy - s * 0.26), fill=(60, 40, 30)
        )
    draw.polygon(
        [(cx, cy - s * 0.05), (cx - s * 0.07, cy + s * 0.15), (cx + s * 0.07, cy + s * 0.15)],
        fill=(170, 130, 115),
    )
    draw.ellipse((cx - s * 0.18, cy + s * 0.28, cx + s * 0.18, cy + s * 0.36), fill=(120, 50, 50))
    return round(cx - s * 0.5), round(cy - s * 0.65), round(cx + s * 0.5), round(cy + s * 0.65)


def contains(outer: Box, inner: Box) -> bool:
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and outer[2] >= inner[2]
        and outer[3] >= inner[3]
    )


def assert_ratio(box: Box, ratio: tuple[int, int]) -> None:
    width, height = box[2] - box[0], box[3] - box[1]
    assert width / height == pytest.approx(ratio[0] / ratio[1], rel=0.01)


def test_matching_ratio_is_only_resized() -> None:
    decision = decide_crop(Image.new("RGB", (800, 600), "gray"), GAME_RATIO)

    assert decision.box == (0, 0, 800, 600)
    assert decision.method is CropMethod.NONE
    assert decision.confidence == 1.0
    assert decision.ratio_change == 0.0
    assert not decision.needs_check


def test_ratio_within_tolerance_counts_as_matching() -> None:
    decision = decide_crop(Image.new("RGB", (801, 600), "gray"), GAME_RATIO)

    assert decision.method is CropMethod.NONE


def test_off_centre_face_is_kept() -> None:
    image = Image.new("RGB", (1200, 400), (90, 110, 130))
    # A busy, salient distractor on the left that saliency alone might prefer.
    draw = ImageDraw.Draw(image)
    for x in range(20, 300, 24):
        draw.rectangle((x, 120, x + 10, 280), fill=(250, 240, 20))
    face = draw_face(image, 1000, 200, 220)
    image = image.filter(ImageFilter.GaussianBlur(2))

    decision = decide_crop(image, GAME_RATIO)

    assert decision.method is CropMethod.FACE
    assert contains(decision.box, face)
    assert_ratio(decision.box, GAME_RATIO)
    assert decision.box[1] == 0 and decision.box[3] == 400
    assert decision.confidence > 0.9


def test_faces_from_an_injected_detector_steer_the_window() -> None:
    image = Image.new("RGB", (900, 300), "gray")

    def detector(gray: GrayImage) -> list[Box]:
        width = gray.shape[1]
        return [(0, 40, width // 10, 120)]  # far left, in analysis pixels

    decision = decide_crop(image, GAME_RATIO, detect_faces=detector)

    assert decision.method is CropMethod.FACE
    assert decision.box[0] == 0


def test_salient_object_is_kept_without_faces() -> None:
    image = Image.new("RGB", (1200, 400), (40, 40, 40))
    ImageDraw.Draw(image).rectangle((1050, 150, 1130, 250), fill=(255, 60, 60))

    decision = decide_crop(image, GAME_RATIO)

    assert decision.method is CropMethod.SALIENCY
    assert contains(decision.box, (1050, 150, 1130, 250))


def test_tall_image_slides_the_window_vertically() -> None:
    image = Image.new("RGB", (400, 1200), (40, 40, 40))
    ImageDraw.Draw(image).rectangle((150, 60, 250, 150), fill=(255, 255, 0))

    decision = decide_crop(image, GAME_RATIO)

    assert decision.box[0] == 0 and decision.box[2] == 400
    assert contains(decision.box, (150, 60, 250, 150))
    assert_ratio(decision.box, GAME_RATIO)


def test_flat_image_falls_back_to_entropy_centred_and_flagged() -> None:
    decision = decide_crop(Image.new("RGB", (1200, 400), (128, 128, 128)), GAME_RATIO)

    assert decision.method is CropMethod.ENTROPY
    assert decision.box == centre_box(1200, 400, 4 / 3)
    assert decision.confidence == 0.0
    assert decision.needs_check


def test_entropy_prefers_the_detailed_side() -> None:
    rng = np.random.default_rng(7)
    pixels = np.full((400, 1200), 128, dtype=np.uint8)
    pixels[:, :400] = rng.integers(0, 256, size=(400, 400), dtype=np.uint8)
    image = Image.fromarray(pixels).convert("RGB")
    weak_saliency = SETTINGS.model_copy(update={"min_saliency_confidence": 1.0})

    decision = decide_crop(image, GAME_RATIO, weak_saliency, detect_faces=lambda gray: [])

    assert decision.method is CropMethod.ENTROPY
    assert decision.box[0] == 0


def test_large_ratio_change_is_flagged_even_when_confident() -> None:
    # 3:1 → 4:3 throws away more than half of the image.
    image = Image.new("RGB", (1200, 400), (40, 40, 40))
    ImageDraw.Draw(image).rectangle((560, 150, 640, 250), fill=(255, 60, 60))

    decision = decide_crop(image, GAME_RATIO)

    assert decision.ratio_change == pytest.approx(1 - 533 / 1200, abs=0.001)
    assert decision.needs_check


def test_small_ratio_change_with_a_clear_subject_is_not_flagged() -> None:
    # 16:9 → 4:3 keeps 75 % of the width.
    image = Image.new("RGB", (1280, 720), (40, 40, 40))
    ImageDraw.Draw(image).rectangle((1000, 300, 1100, 400), fill=(255, 60, 60))

    decision = decide_crop(image, GAME_RATIO)

    assert decision.ratio_change == pytest.approx(0.25)
    assert contains(decision.box, (1000, 300, 1100, 400))
    assert not decision.needs_check


def test_haar_detector_finds_the_drawn_face() -> None:
    image = Image.new("RGB", (600, 400), (90, 110, 130))
    draw_face(image, 300, 200, 220)
    gray = np.asarray(image.convert("L"), dtype=np.uint8)

    faces = haar_face_detector(SETTINGS)(gray)

    assert len(faces) == 1


def test_centre_box_matches_the_resizer_tool() -> None:
    assert centre_box(1920, 1080, 4 / 3) == (240, 0, 1680, 1080)
    assert centre_box(600, 900, 4 / 3) == (0, 225, 600, 675)


def test_clamp_box_moves_inside_and_keeps_size() -> None:
    assert clamp_box((-50, 10, 350, 310), 1000, 300) == (0, 0, 400, 300)
    assert clamp_box((900, 0, 1300, 300), 1000, 300) == (600, 0, 1000, 300)
    assert clamp_box((0, 0, 2000, 300), 1000, 300) == (0, 0, 1000, 300)


def test_best_offset_breaks_ties_towards_the_centre() -> None:
    assert best_offset(np.ones(10), 4) == 3
    assert best_offset(np.array([0, 0, 0, 0, 0, 0, 0, 5, 5, 0.0]), 2) == 7


def test_concentration_is_zero_for_even_and_one_for_contained() -> None:
    even = np.ones(10)
    assert concentration(even, 0, 5) == pytest.approx(0.0)
    peaked = np.array([0, 0, 1, 1, 0, 0, 0, 0, 0, 0.0])
    assert concentration(peaked, 1, 5) == pytest.approx(1.0)
    assert concentration(np.zeros(10), 0, 5) == 0.0
