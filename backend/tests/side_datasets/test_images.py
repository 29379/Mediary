import io
from pathlib import Path

import pytest
from PIL import Image

from mediary.side_datasets.images import (
    ImageError,
    ItemImageStore,
    image_url,
    uploaded_name,
)
from mediary.side_datasets.parameters import ImageSettings

SETTINGS = ImageSettings(max_bytes=50_000, formats=("PNG", "JPEG"))


def image_bytes(fmt: str = "PNG", colour: str = "red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 6), colour).save(buffer, format=fmt)
    return buffer.getvalue()


def test_save_names_by_content_and_serves_the_file(tmp_path: Path) -> None:
    store = ItemImageStore(tmp_path, SETTINGS)
    data = image_bytes()
    image_path = store.save(data)
    assert image_path.startswith("upload:") and image_path.endswith(".png")
    assert store.save(data) == image_path  # same content, same file
    name = uploaded_name(image_path)
    assert name is not None
    stored = store.path(name)
    assert stored is not None and stored.read_bytes() == data
    assert image_url(image_path) == f"/api/side-datasets/images/{name}"

    store.discard(image_path)
    assert store.path(name) is None


def test_sheet_paths_and_bad_names_have_no_file(tmp_path: Path) -> None:
    store = ItemImageStore(tmp_path, SETTINGS)
    assert uploaded_name("img/b1.png") is None
    assert uploaded_name(None) is None
    assert uploaded_name("upload:../../secret.png") is None
    assert image_url("img/b1.png") is None
    assert store.path("../config.local.toml") is None
    store.discard("img/b1.png")  # nothing to delete, no error


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "at most"),
        (b"x" * 50_001, "at most"),
        (b"not an image", "can read"),
        (image_bytes("GIF"), "can read"),  # GIF is not in SETTINGS.formats: never parsed
    ],
)
def test_refuses_what_is_not_an_accepted_image(tmp_path: Path, data: bytes, message: str) -> None:
    with pytest.raises(ImageError, match=message):
        ItemImageStore(tmp_path, SETTINGS).save(data)
    assert not any(tmp_path.iterdir())
