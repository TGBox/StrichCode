"""Headless UI integration tests for MainWindow, worker, tools, and themes."""

import time
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from src.core.models import CropRect, EraserStroke
from src.ui.canvas import ToolMode
from src.ui.main_window import MainWindow
from src.ui.themes import ThemeMode


def _create_sample_png(path: Path, width: int = 160, height: int = 120) -> None:
    img = np.full((height, width, 3), 245, dtype=np.uint8)
    cv2.rectangle(img, (25, 25), (135, 95), (20, 20, 20), thickness=4)
    cv2.imwrite(str(path), img)


def _wait_until(app: QApplication, predicate: object, timeout_sec: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        app.processEvents()
        if callable(predicate) and predicate():
            return True
        time.sleep(0.01)
    return False


def _make_window(tmp_path: Path) -> MainWindow:
    settings = QSettings(str(tmp_path / "test_settings.ini"), QSettings.Format.IniFormat)
    return MainWindow(settings=settings)


def test_main_window_load_process_erase_crop_and_theme(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    win = _make_window(tmp_path)
    try:
        sample_path = tmp_path / "sample.png"
        _create_sample_png(sample_path)

        assert win.load_image(sample_path)
        assert _wait_until(qapp, lambda: win._final_template_gray is not None)
        assert win.canvas.has_image()
        assert win.export_png_action.isEnabled()

        # Switch preset
        win.apply_preset("light_tracing")
        assert _wait_until(
            qapp,
            lambda: (
                win._final_template_gray is not None
                and int(np.min(win._final_template_gray)) >= 140
            ),
        )

        # Eraser stroke + Undo + Redo
        stroke = EraserStroke(points=((0.2, 0.2), (0.8, 0.2)), radius=0.05)
        win._on_stroke_completed(stroke)
        assert len(win._eraser_strokes) == 1
        assert win.undo_action.isEnabled()

        win.undo_eraser()
        assert len(win._eraser_strokes) == 0
        assert win.redo_action.isEnabled()

        win.redo_eraser()
        assert len(win._eraser_strokes) == 1

        # Rotate & Crop
        win.rotate_image(1)
        assert _wait_until(
            qapp,
            lambda: win._working_rgb is not None and win._working_rgb.shape[:2] == (160, 120),
        )

        win.set_tool_mode(ToolMode.CROP)
        assert win.canvas.tool_mode() == ToolMode.CROP
        win._on_crop_confirmed(CropRect(0.1, 0.1, 0.5, 0.5))
        assert win.canvas.tool_mode() == ToolMode.PAN
        assert _wait_until(
            qapp,
            lambda: win._working_rgb is not None and win._working_rgb.shape[:2] == (80, 60),
        )

        win.reset_crop()
        assert _wait_until(
            qapp,
            lambda: win._working_rgb is not None and win._working_rgb.shape[:2] == (160, 120),
        )

        # Theme & Fullscreen toggles
        assert win._theme == ThemeMode.DARK
        win.toggle_theme()
        assert win._theme == ThemeMode.LIGHT
        win.toggle_fullscreen()
        qapp.processEvents()
        win.toggle_fullscreen()
        qapp.processEvents()
    finally:
        win.close()
        qapp.processEvents()
