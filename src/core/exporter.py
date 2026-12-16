"""PNG, A4 PDF export, and direct printing utilities."""

from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QMarginsF, QRect, Qt
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtPrintSupport import QPrinter

from src.core.image_io import numpy_gray_to_qimage
from src.core.models import PageOrientation


def resolve_orientation(
    width: int,
    height: int,
    orientation: PageOrientation,
) -> QPageLayout.Orientation:
    """Resolve PageOrientation into a Qt QPageLayout.Orientation."""
    if orientation == PageOrientation.PORTRAIT:
        return QPageLayout.Orientation.Portrait
    if orientation == PageOrientation.LANDSCAPE:
        return QPageLayout.Orientation.Landscape
    return (
        QPageLayout.Orientation.Portrait if height >= width else QPageLayout.Orientation.Landscape
    )


def _compute_centered_target_rect(
    viewport: QRect,
    image_width: int,
    image_height: int,
) -> QRect:
    """Compute a centered aspect-ratio-preserving target rectangle inside viewport."""
    if image_width <= 0 or image_height <= 0 or viewport.width() <= 0 or viewport.height() <= 0:
        return viewport
    scale = min(viewport.width() / image_width, viewport.height() / image_height)
    target_w = max(1, round(image_width * scale))
    target_h = max(1, round(image_height * scale))
    x = viewport.x() + (viewport.width() - target_w) // 2
    y = viewport.y() + (viewport.height() - target_h) // 2
    return QRect(x, y, target_w, target_h)


def export_png(image_gray: np.ndarray, output_path: Path) -> None:
    """Save a grayscale template image as a PNG file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    contiguous = np.ascontiguousarray(image_gray, dtype=np.uint8)
    Image.fromarray(contiguous, mode="L").save(output_path, format="PNG")


def export_pdf(
    image_gray: np.ndarray,
    output_path: Path,
    orientation: PageOrientation = PageOrientation.AUTO,
    margin_mm: float = 10.0,
    dpi: int = 300,
) -> None:
    """Export a grayscale template image centered on an A4 PDF page."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    height, width = image_gray.shape[:2]
    qt_orientation = resolve_orientation(width, height, orientation)
    clamped_margin = max(0.0, float(margin_mm))

    writer = QPdfWriter(str(output_path))
    writer.setResolution(dpi)
    layout = QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        qt_orientation,
        QMarginsF(clamped_margin, clamped_margin, clamped_margin, clamped_margin),
        QPageLayout.Unit.Millimeter,
    )
    writer.setPageLayout(layout)

    qimage = numpy_gray_to_qimage(image_gray)
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(f"PDF-Datei konnte nicht erstellt werden: {output_path}")
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        viewport = painter.viewport()
        painter.fillRect(viewport, Qt.GlobalColor.white)
        target = _compute_centered_target_rect(viewport, qimage.width(), qimage.height())
        painter.drawImage(target, qimage)
    finally:
        painter.end()


def configure_printer_for_image(
    printer: QPrinter,
    width: int,
    height: int,
    orientation: PageOrientation = PageOrientation.AUTO,
    margin_mm: float = 10.0,
) -> None:
    """Configure a QPrinter with A4 page size, resolved orientation, and margins."""
    qt_orientation = resolve_orientation(width, height, orientation)
    clamped_margin = max(0.0, float(margin_mm))
    layout = QPageLayout(
        QPageSize(QPageSize.PageSizeId.A4),
        qt_orientation,
        QMarginsF(clamped_margin, clamped_margin, clamped_margin, clamped_margin),
        QPageLayout.Unit.Millimeter,
    )
    printer.setPageLayout(layout)


def render_to_printer(image_gray: np.ndarray, printer: QPrinter) -> bool:
    """Render a grayscale template centered on the given QPrinter."""
    qimage = numpy_gray_to_qimage(image_gray)
    painter = QPainter()
    if not painter.begin(printer):
        return False
    try:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        viewport = painter.viewport()
        painter.fillRect(viewport, Qt.GlobalColor.white)
        target = _compute_centered_target_rect(viewport, qimage.width(), qimage.height())
        painter.drawImage(target, qimage)
    finally:
        painter.end()
    return True
