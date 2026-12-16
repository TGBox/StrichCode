"""Image loading, size capping, and Qt QImage conversion utilities."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from PySide6.QtGui import QImage

SUPPORTED_EXTENSIONS: tuple[str, ...] = (
    ".png",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".webp",
    ".tif",
    ".tiff",
)

FILE_DIALOG_FILTER = "Bilder (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff);;Alle Dateien (*.*)"


def is_supported_image_path(path: Path) -> bool:
    """Return True if path has a supported image file extension."""
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def load_image_rgb(path: Path) -> np.ndarray:
    """Load an image from disk as a contiguous uint8 RGB NumPy array.

    Handles Windows Unicode paths via Pillow, applies EXIF orientation tags,
    and composites transparent backgrounds onto pure white.
    """
    if not path.is_file():
        raise FileNotFoundError(f"Datei wurde nicht gefunden: {path}")

    with Image.open(path) as img:
        transposed = ImageOps.exif_transpose(img)
        has_alpha = "A" in transposed.mode or (
            transposed.mode == "P" and "transparency" in transposed.info
        )
        if has_alpha:
            rgba = transposed.convert("RGBA")
            white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            composited = Image.alpha_composite(white_bg, rgba)
            rgb_img = composited.convert("RGB")
        else:
            rgb_img = transposed.convert("RGB")

        arr = np.asarray(rgb_img, dtype=np.uint8)
        return np.ascontiguousarray(arr)


def cap_image_size(image: np.ndarray, max_dimension: int = 2400) -> np.ndarray:
    """Downscale image proportionally if its longest side exceeds max_dimension."""
    if max_dimension <= 0:
        raise ValueError("max_dimension must be positive")
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest <= max_dimension:
        return image

    scale = max_dimension / float(longest)
    new_width = max(1, round(width * scale))
    new_height = max(1, round(height * scale))
    resized = cv2.resize(image, (new_width, new_height), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(resized)


def numpy_rgb_to_qimage(image_rgb: np.ndarray) -> QImage:
    """Convert an (H, W, 3) uint8 RGB NumPy array into an owned QImage."""
    if image_rgb.ndim != 3 or image_rgb.shape[2] != 3:
        raise ValueError(f"Expected (H, W, 3) RGB array, got shape {image_rgb.shape}")
    contiguous = np.ascontiguousarray(image_rgb, dtype=np.uint8)
    height, width, _ = contiguous.shape
    bytes_per_line = width * 3
    qimg = QImage(
        contiguous.data,
        width,
        height,
        bytes_per_line,
        QImage.Format.Format_RGB888,
    )
    return qimg.copy()


def numpy_gray_to_qimage(image_gray: np.ndarray) -> QImage:
    """Convert an (H, W) uint8 grayscale NumPy array into an owned QImage."""
    if image_gray.ndim != 2:
        raise ValueError(f"Expected (H, W) grayscale array, got shape {image_gray.shape}")
    contiguous = np.ascontiguousarray(image_gray, dtype=np.uint8)
    height, width = contiguous.shape
    qimg = QImage(
        contiguous.data,
        width,
        height,
        width,
        QImage.Format.Format_Grayscale8,
    )
    return qimg.copy()
