"""Tests for PNG and A4 PDF export."""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from PySide6.QtGui import QPageLayout

from src.core.exporter import export_pdf, export_png, resolve_orientation
from src.core.models import PageOrientation


def test_export_png_unicode_path(tmp_path: Path) -> None:
    out_path = tmp_path / "Abpaus_Vorlage_äöü.png"
    template = np.full((32, 48), 255, dtype=np.uint8)
    template[10:20, 10:30] = 35

    export_png(template, out_path)
    assert out_path.is_file()

    with Image.open(out_path) as loaded:
        assert loaded.mode == "L"
        assert loaded.size == (48, 32)
        arr = np.asarray(loaded)
        assert np.array_equal(arr, template)


@pytest.mark.parametrize(
    "orientation",
    [PageOrientation.AUTO, PageOrientation.PORTRAIT, PageOrientation.LANDSCAPE],
)
def test_export_pdf_creates_valid_pdf(
    qapp: object,
    tmp_path: Path,
    orientation: PageOrientation,
) -> None:
    out_path = tmp_path / f"vorlage_{orientation.value}.pdf"
    template = np.full((120, 180), 255, dtype=np.uint8)
    template[20:100, 40:140] = 60

    export_pdf(template, out_path, orientation=orientation, margin_mm=12.0)
    assert out_path.is_file()
    header = out_path.read_bytes()[:5]
    assert header == b"%PDF-"


def test_resolve_orientation() -> None:
    assert resolve_orientation(800, 1200, PageOrientation.AUTO) == QPageLayout.Orientation.Portrait
    assert resolve_orientation(1200, 800, PageOrientation.AUTO) == QPageLayout.Orientation.Landscape
    assert (
        resolve_orientation(1200, 800, PageOrientation.PORTRAIT) == QPageLayout.Orientation.Portrait
    )
    assert (
        resolve_orientation(800, 1200, PageOrientation.LANDSCAPE)
        == QPageLayout.Orientation.Landscape
    )
