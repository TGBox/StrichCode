"""Tests for image loading, EXIF orientation, alpha compositing, and QImage conversion."""

from pathlib import Path

import numpy as np
from PIL import Image

from src.core.image_io import load_image_rgb, numpy_gray_to_qimage, numpy_rgb_to_qimage


def test_load_image_rgb_unicode_path_and_alpha_compositing(tmp_path: Path) -> None:
    img_path = tmp_path / "Vorlage_äöüß.png"
    rgba = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
    rgba.putpixel((5, 5), (200, 10, 20, 255))
    rgba.save(img_path, format="PNG")

    loaded = load_image_rgb(img_path)
    assert loaded.shape == (10, 20, 3)
    assert loaded.dtype == np.uint8
    # Transparent pixels become pure white
    assert tuple(loaded[0, 0]) == (255, 255, 255)
    # Opaque pixel preserved
    assert tuple(loaded[5, 5]) == (200, 10, 20)


def test_load_image_rgb_respects_exif_orientation(tmp_path: Path) -> None:
    jpg_path = tmp_path / "rotated.jpg"
    img = Image.new("RGB", (30, 10), (10, 20, 30))
    exif = img.getexif()
    exif[274] = 6  # Orientation 6 = 90 degrees CW rotation needed
    img.save(jpg_path, format="JPEG", exif=exif)

    loaded = load_image_rgb(jpg_path)
    # 30x10 rotated 90 deg becomes 10x30 (H=30, W=10)
    assert loaded.shape == (30, 10, 3)


def test_numpy_to_qimage_owns_memory(qapp: object) -> None:
    rgb = np.full((12, 16, 3), 120, dtype=np.uint8)
    q_rgb = numpy_rgb_to_qimage(rgb)
    del rgb
    assert not q_rgb.isNull()
    assert q_rgb.width() == 16
    assert q_rgb.height() == 12
    assert q_rgb.pixelColor(4, 4).red() == 120

    gray = np.full((14, 18), 90, dtype=np.uint8)
    q_gray = numpy_gray_to_qimage(gray)
    del gray
    assert not q_gray.isNull()
    assert q_gray.width() == 18
    assert q_gray.height() == 14
    assert q_gray.pixelColor(2, 2).red() == 90
