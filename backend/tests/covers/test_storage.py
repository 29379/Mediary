import io
from pathlib import Path

import pytest
from PIL import Image

from mediary.covers.storage import (
    DERIVATIVE_KINDS,
    CoverStore,
    CoverStoreError,
    content_hash,
    decode_image,
    render,
)
from mediary.library.enums import Medium
from mediary.library.media import load_media_settings

GAME_SIZES = load_media_settings()[Medium.GAME].cover_sizes


def png_bytes(size: tuple[int, int] = (300, 200), colour: str = "red", mode: str = "RGB") -> bytes:
    buffer = io.BytesIO()
    Image.new(mode, size, colour).save(buffer, format="PNG")
    return buffer.getvalue()


def test_identical_bytes_give_the_same_hash_and_file(tmp_path: Path) -> None:
    store = CoverStore.for_data_dir(tmp_path)
    data = png_bytes()

    first = store.save_original(data)
    second = store.save_original(bytes(data))

    assert first == second
    assert first.hash == content_hash(data)
    assert first.file_name == f"{first.hash}.png"
    assert (first.width, first.height) == (300, 200)
    assert store.original_path(first.file_name) == tmp_path / "covers" / "orig" / first.file_name
    assert store.original_path(first.file_name).read_bytes() == data
    assert len(list((tmp_path / "covers" / "orig").iterdir())) == 1


def test_different_bytes_give_different_hashes(tmp_path: Path) -> None:
    store = CoverStore.for_data_dir(tmp_path)

    assert (
        store.save_original(png_bytes()).hash != store.save_original(png_bytes(colour="blue")).hash
    )


def test_jpeg_keeps_its_extension(tmp_path: Path) -> None:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), "green").save(buffer, format="JPEG")

    stored = CoverStore.for_data_dir(tmp_path).save_original(buffer.getvalue())

    assert stored.file_name.endswith(".jpg")


def test_unreadable_bytes_are_refused(tmp_path: Path) -> None:
    store = CoverStore.for_data_dir(tmp_path)

    with pytest.raises(CoverStoreError):
        store.save_original(b"<html>not an image</html>")
    assert not (tmp_path / "covers").exists()


def test_derivatives_have_exact_sizes(tmp_path: Path) -> None:
    store = CoverStore.for_data_dir(tmp_path)
    stored = store.save_original(png_bytes((1000, 500)))
    image = store.open_original(stored.file_name)

    key = store.write_derivatives(image, (100, 0, 767, 500), GAME_SIZES)

    expected = {"full": (960, 720), "tile": (240, 180), "thumb": (120, 90)}
    for kind in DERIVATIVE_KINDS:
        path = store.derivative_path(kind, key)
        assert path == tmp_path / "covers" / kind / f"{key}.webp"
        with Image.open(path) as derivative:
            assert derivative.format == "WEBP"
            assert derivative.size == expected[kind]


def test_same_crop_gives_the_same_key_and_a_new_crop_a_new_one(tmp_path: Path) -> None:
    store = CoverStore.for_data_dir(tmp_path)
    image = Image.linear_gradient("L").convert("RGB").resize((400, 300))

    first = store.write_derivatives(image, (0, 0, 400, 300), GAME_SIZES)
    again = store.write_derivatives(image, (0, 0, 400, 300), GAME_SIZES)
    other = store.write_derivatives(image, (0, 0, 200, 150), GAME_SIZES)

    assert first == again
    assert other != first
    assert first == content_hash(store.derivative_path("full", first).read_bytes())


def test_transparency_is_flattened_onto_the_background() -> None:
    image = decode_image(png_bytes((10, 10), colour="#ff000000", mode="RGBA"), (0, 0, 255))

    assert image.mode == "RGB"
    assert image.getpixel((5, 5)) == (0, 0, 255)


def test_exif_orientation_is_applied() -> None:
    buffer = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90° clockwise on display
    Image.new("RGB", (40, 20), "white").save(buffer, format="JPEG", exif=exif)

    assert decode_image(buffer.getvalue()).size == (20, 40)


def test_render_crops_then_resizes() -> None:
    image = Image.new("RGB", (200, 100), "black")
    image.paste((255, 255, 255), (100, 0, 200, 100))

    result = render(image, (100, 0, 200, 75), (40, 30))

    assert result.size == (40, 30)
    assert result.getpixel((20, 15)) == (255, 255, 255)
