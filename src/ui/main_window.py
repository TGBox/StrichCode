"""Main application window coordinating document state, worker thread, and UI."""

from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QToolBar,
    QWidget,
)

from src.core.exporter import (
    configure_printer_for_image,
    export_pdf,
    export_png,
    render_to_printer,
)
from src.core.image_io import (
    FILE_DIALOG_FILTER,
    load_image_rgb,
    numpy_gray_to_qimage,
    numpy_rgb_to_qimage,
)
from src.core.models import CropRect, EraserStroke, TemplateParams, TransformState
from src.core.pipeline import (
    apply_eraser_strokes,
    apply_transform,
    flip_transform,
    rotate_transform_cw,
    transform_strokes_crop,
    transform_strokes_flip,
    transform_strokes_rotate_cw,
)
from src.core.presets import PRESETS, get_preset_by_id
from src.core.worker import ProcessingWorker
from src.ui.canvas import CropAspectMode, TemplateCanvas, ToolMode
from src.ui.control_panel import ControlPanel
from src.ui.themes import ThemeMode, get_stylesheet


class MainWindow(QMainWindow):
    """Primary desktop window for StrichCode."""

    _process_requested = Signal(int, object, object)

    def __init__(
        self,
        settings: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("StrichCode – Abpausvorlagen")
        self.resize(1240, 820)

        self._settings = settings or QSettings("StrichCode", "StrichCode")
        self._theme = self._load_theme_setting()
        self._last_dir = self._load_last_dir_setting()

        # Document state
        self._source_path: Path | None = None
        self._source_rgb: np.ndarray | None = None
        self._transform = TransformState()
        self._working_rgb: np.ndarray | None = None
        self._params: TemplateParams = PRESETS[0].params
        self._base_template_gray: np.ndarray | None = None
        self._final_template_gray: np.ndarray | None = None
        self._eraser_strokes: list[EraserStroke] = []
        self._redo_strokes: list[EraserStroke] = []
        self._request_id = 0

        # Background worker thread
        self._worker = ProcessingWorker()
        self._worker_thread = QThread(self)
        self._worker.moveToThread(self._worker_thread)
        self._process_requested.connect(self._worker.process)
        self._worker.result_ready.connect(self._on_worker_result)
        self._worker.error_occurred.connect(self._on_worker_error)
        self._worker_thread.start()

        # Debounce timer for live slider adjustments
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(60)
        self._debounce_timer.timeout.connect(self._dispatch_processing)

        self._build_ui()
        self._build_actions_and_menus()
        self._connect_signals()
        self._apply_theme(self._theme)
        self._restore_window_geometry()
        self._update_action_states()

    def _build_ui(self) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.canvas = TemplateCanvas(splitter)
        self.control_panel = ControlPanel(splitter)
        self.control_panel.set_params(self._params, preset_id=PRESETS[0].id)

        splitter.addWidget(self.canvas)
        splitter.addWidget(self.control_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([900, 340])
        self.setCentralWidget(splitter)

        self._status_file_label = QLabel("Kein Bild geladen")
        self._status_zoom_label = QLabel("100 %")
        self._status_state_label = QLabel("Bereit")
        self.statusBar().addWidget(self._status_file_label, stretch=1)
        self.statusBar().addPermanentWidget(self._status_zoom_label)
        self.statusBar().addPermanentWidget(self._status_state_label)

    def _build_actions_and_menus(self) -> None:
        # File actions
        self.open_action = QAction("Bild öffnen...", self)
        self.open_action.setShortcut(QKeySequence.StandardKey.Open)
        self.open_action.triggered.connect(self.open_file_dialog)

        self.export_png_action = QAction("Als PNG speichern...", self)
        self.export_png_action.setShortcut(QKeySequence.StandardKey.Save)
        self.export_png_action.triggered.connect(self.export_png_dialog)

        self.export_pdf_action = QAction("Als PDF speichern (A4)...", self)
        self.export_pdf_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.export_pdf_action.triggered.connect(self.export_pdf_dialog)

        self.print_action = QAction("Drucken...", self)
        self.print_action.setShortcut(QKeySequence.StandardKey.Print)
        self.print_action.triggered.connect(self.print_dialog)

        self.quit_action = QAction("Beenden", self)
        self.quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        self.quit_action.triggered.connect(self.close)

        # Edit / Tool actions
        self.undo_action = QAction("Rückgängig", self)
        self.undo_action.setShortcut(QKeySequence.StandardKey.Undo)
        self.undo_action.setToolTip("Letzten Radierstrich rückgängig machen (Strg+Z)")
        self.undo_action.triggered.connect(self.undo_eraser)

        self.redo_action = QAction("Wiederholen", self)
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.redo_action.setToolTip("Radierstrich wiederherstellen (Strg+Y)")
        self.redo_action.triggered.connect(self.redo_eraser)

        self.tool_pan_action = QAction("Verschieben", self)
        self.tool_pan_action.setCheckable(True)
        self.tool_pan_action.setChecked(True)
        self.tool_pan_action.setToolTip("Ansicht verschieben und zoomen")
        self.tool_pan_action.triggered.connect(lambda: self.set_tool_mode(ToolMode.PAN))

        self.tool_eraser_action = QAction("Radierer", self)
        self.tool_eraser_action.setCheckable(True)
        self.tool_eraser_action.setToolTip("Störende Linien wegradieren")
        self.tool_eraser_action.triggered.connect(lambda: self.set_tool_mode(ToolMode.ERASER))

        self.tool_crop_action = QAction("Zuschneiden", self)
        self.tool_crop_action.setCheckable(True)
        self.tool_crop_action.setToolTip("Bildausschnitt festlegen")
        self.tool_crop_action.triggered.connect(lambda: self.set_tool_mode(ToolMode.CROP))

        self._tool_group = QActionGroup(self)
        self._tool_group.setExclusive(True)
        self._tool_group.addAction(self.tool_pan_action)
        self._tool_group.addAction(self.tool_eraser_action)
        self._tool_group.addAction(self.tool_crop_action)

        self.rotate_left_action = QAction("90° ↺", self)
        self.rotate_left_action.setToolTip("90° gegen den Uhrzeigersinn drehen")
        self.rotate_left_action.triggered.connect(lambda: self.rotate_image(3))

        self.rotate_right_action = QAction("90° ↻", self)
        self.rotate_right_action.setToolTip("90° im Uhrzeigersinn drehen")
        self.rotate_right_action.triggered.connect(lambda: self.rotate_image(1))

        self.flip_h_action = QAction("Spiegeln ↔", self)
        self.flip_h_action.setToolTip("Horizontal spiegeln")
        self.flip_h_action.triggered.connect(lambda: self.flip_image(horizontal=True))

        self.flip_v_action = QAction("Spiegeln ↕", self)
        self.flip_v_action.setToolTip("Vertikal spiegeln")
        self.flip_v_action.triggered.connect(lambda: self.flip_image(vertical=True))

        self.reset_crop_action = QAction("Zuschnitt zurücksetzen", self)
        self.reset_crop_action.triggered.connect(self.reset_crop)

        # View actions
        self.fit_view_action = QAction("Einpassen", self)
        self.fit_view_action.setShortcut(QKeySequence("Ctrl+0"))
        self.fit_view_action.triggered.connect(self.canvas.fit_to_view)

        self.actual_size_action = QAction("100 %", self)
        self.actual_size_action.setShortcut(QKeySequence("Ctrl+1"))
        self.actual_size_action.triggered.connect(self.canvas.zoom_actual)

        self.zoom_in_action = QAction("Vergrößern", self)
        self.zoom_in_action.setShortcut(QKeySequence.StandardKey.ZoomIn)
        self.zoom_in_action.triggered.connect(self.canvas.zoom_in)

        self.zoom_out_action = QAction("Verkleinern", self)
        self.zoom_out_action.setShortcut(QKeySequence.StandardKey.ZoomOut)
        self.zoom_out_action.triggered.connect(self.canvas.zoom_out)

        self.fullscreen_action = QAction("Vollbild", self)
        self.fullscreen_action.setCheckable(True)
        self.fullscreen_action.setShortcut(QKeySequence("F11"))
        self.fullscreen_action.triggered.connect(self.toggle_fullscreen)

        self.theme_action = QAction("Dunkles Design", self)
        self.theme_action.setCheckable(True)
        self.theme_action.setChecked(self._theme == ThemeMode.DARK)
        self.theme_action.setToolTip("Zwischen hellem und dunklem Design wechseln")
        self.theme_action.triggered.connect(self.toggle_theme)

        # Help actions
        self.help_action = QAction("Bedienungshinweise", self)
        self.help_action.triggered.connect(self._show_help_dialog)

        self.about_action = QAction("Über StrichCode", self)
        self.about_action.triggered.connect(self._show_about_dialog)

        # Menu Bar
        file_menu = self.menuBar().addMenu("&Datei")
        file_menu.addAction(self.open_action)
        file_menu.addSeparator()
        file_menu.addAction(self.export_png_action)
        file_menu.addAction(self.export_pdf_action)
        file_menu.addAction(self.print_action)
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)

        edit_menu = self.menuBar().addMenu("&Bearbeiten")
        edit_menu.addAction(self.undo_action)
        edit_menu.addAction(self.redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.tool_pan_action)
        edit_menu.addAction(self.tool_eraser_action)
        edit_menu.addAction(self.tool_crop_action)
        edit_menu.addAction(self.reset_crop_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self.rotate_left_action)
        edit_menu.addAction(self.rotate_right_action)
        edit_menu.addAction(self.flip_h_action)
        edit_menu.addAction(self.flip_v_action)

        view_menu = self.menuBar().addMenu("&Ansicht")
        view_menu.addAction(self.fit_view_action)
        view_menu.addAction(self.actual_size_action)
        view_menu.addAction(self.zoom_in_action)
        view_menu.addAction(self.zoom_out_action)
        view_menu.addSeparator()
        view_menu.addAction(self.theme_action)
        view_menu.addAction(self.fullscreen_action)

        help_menu = self.menuBar().addMenu("&Hilfe")
        help_menu.addAction(self.help_action)
        help_menu.addAction(self.about_action)

        # Toolbar
        toolbar = QToolBar("Werkzeugleiste", self)
        toolbar.setObjectName("mainToolbar")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)

        toolbar.addAction(self.open_action)
        toolbar.addAction(self.export_png_action)
        toolbar.addAction(self.export_pdf_action)
        toolbar.addAction(self.print_action)
        toolbar.addSeparator()
        toolbar.addAction(self.tool_pan_action)
        toolbar.addAction(self.tool_eraser_action)
        toolbar.addAction(self.tool_crop_action)
        toolbar.addSeparator()
        toolbar.addAction(self.undo_action)
        toolbar.addAction(self.redo_action)
        toolbar.addSeparator()
        toolbar.addAction(self.rotate_left_action)
        toolbar.addAction(self.rotate_right_action)
        toolbar.addAction(self.flip_h_action)
        toolbar.addAction(self.flip_v_action)
        toolbar.addSeparator()
        toolbar.addAction(self.fit_view_action)
        toolbar.addAction(self.actual_size_action)
        toolbar.addAction(self.theme_action)
        toolbar.addAction(self.fullscreen_action)

    def _connect_signals(self) -> None:
        self.canvas.file_dropped.connect(self.load_image)
        self.canvas.open_file_requested.connect(self.open_file_dialog)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.stroke_completed.connect(self._on_stroke_completed)
        self.canvas.crop_confirmed.connect(self._on_crop_confirmed)
        self.canvas.crop_cancelled.connect(self._on_crop_cancelled)
        self.canvas.brush_size_delta.connect(self.control_panel.adjust_brush_size)

        self.control_panel.preset_selected.connect(self.apply_preset)
        self.control_panel.params_changed.connect(self._on_params_changed)
        self.control_panel.reset_params_requested.connect(self.reset_params)
        self.control_panel.brush_radius_changed.connect(self.canvas.set_brush_radius_norm)
        self.control_panel.clear_strokes_requested.connect(self.clear_eraser_strokes)
        self.control_panel.crop_aspect_changed.connect(self._on_crop_aspect_changed)
        self.control_panel.crop_apply_requested.connect(self._apply_active_crop)
        self.control_panel.crop_cancel_requested.connect(self._on_crop_cancelled)
        self.control_panel.crop_reset_requested.connect(self.reset_crop)
        self.control_panel.view_mode_changed.connect(self.canvas.set_view_mode)
        self.control_panel.overlay_opacity_changed.connect(self.canvas.set_overlay_opacity)
        self.control_panel.export_png_requested.connect(self.export_png_dialog)
        self.control_panel.export_pdf_requested.connect(self.export_pdf_dialog)
        self.control_panel.print_requested.connect(self.print_dialog)

    def load_image(self, path: Path) -> bool:
        """Load an image file from disk, initialize document state, and trigger processing."""
        try:
            rgb = load_image_rgb(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                "Bild konnte nicht geladen werden",
                f"Die Datei „{path.name}“ konnte nicht geöffnet werden:\n{exc}",
            )
            return False

        self._source_path = path
        self._last_dir = path.parent
        self._source_rgb = rgb
        self._transform = TransformState()
        self._eraser_strokes.clear()
        self._redo_strokes.clear()
        self._base_template_gray = None
        self._final_template_gray = None

        self._working_rgb = apply_transform(self._source_rgb, self._transform)
        self.set_tool_mode(ToolMode.PAN)

        orig_qimg = numpy_rgb_to_qimage(self._working_rgb)
        self.canvas.set_images(orig_qimg, None, reset_view=True)

        self.control_panel.set_has_image(True)
        self._update_action_states()
        self._update_file_status()
        self._schedule_processing(immediate=True)
        return True

    def open_file_dialog(self) -> None:
        """Open a file dialog to choose an input image."""
        start_dir = str(self._last_dir) if self._last_dir.exists() else ""
        selected, _ = QFileDialog.getOpenFileName(
            self,
            "Bild öffnen",
            start_dir,
            FILE_DIALOG_FILTER,
        )
        if selected:
            self.load_image(Path(selected))

    def export_png_dialog(self) -> None:
        """Save the current template as a PNG file."""
        if self._final_template_gray is None:
            return
        default_name = self._suggested_export_name(".png")
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Als PNG speichern",
            str(self._last_dir / default_name),
            "PNG-Bild (*.png)",
        )
        if not selected:
            return
        output_path = Path(selected)
        if output_path.suffix.lower() != ".png":
            output_path = output_path.with_suffix(".png")
        try:
            export_png(self._final_template_gray, output_path)
            self._last_dir = output_path.parent
            self._status_state_label.setText(f"PNG gespeichert: {output_path.name}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                "Export fehlgeschlagen",
                f"Die PNG-Datei konnte nicht gespeichert werden:\n{exc}",
            )

    def export_pdf_dialog(self) -> None:
        """Save the current template as an A4 PDF file."""
        if self._final_template_gray is None:
            return
        default_name = self._suggested_export_name(".pdf")
        selected, _ = QFileDialog.getSaveFileName(
            self,
            "Als PDF speichern (A4)",
            str(self._last_dir / default_name),
            "PDF-Dokument (*.pdf)",
        )
        if not selected:
            return
        output_path = Path(selected)
        if output_path.suffix.lower() != ".pdf":
            output_path = output_path.with_suffix(".pdf")
        try:
            export_pdf(
                self._final_template_gray,
                output_path,
                orientation=self.control_panel.selected_orientation(),
                margin_mm=float(self.control_panel.selected_margin_mm()),
            )
            self._last_dir = output_path.parent
            self._status_state_label.setText(f"PDF gespeichert: {output_path.name}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                "PDF-Export fehlgeschlagen",
                f"Die PDF-Datei konnte nicht gespeichert werden:\n{exc}",
            )

    def print_dialog(self) -> None:
        """Open the system print dialog and print the current template on A4."""
        if self._final_template_gray is None:
            return
        height, width = self._final_template_gray.shape[:2]
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        configure_printer_for_image(
            printer,
            width,
            height,
            orientation=self.control_panel.selected_orientation(),
            margin_mm=float(self.control_panel.selected_margin_mm()),
        )
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("Vorlage drucken")
        if dialog.exec() != QPrintDialog.DialogCode.Accepted:
            return

        try:
            ok = render_to_printer(self._final_template_gray, printer)
            if not ok:
                raise OSError("Druckauftrag konnte nicht gestartet werden.")
            self._status_state_label.setText("Druckauftrag gesendet")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self,
                "Drucken fehlgeschlagen",
                f"Die Vorlage konnte nicht gedruckt werden:\n{exc}",
            )

    def apply_preset(self, preset_id: str) -> None:
        """Apply a named preset and trigger immediate template regeneration."""
        preset = get_preset_by_id(preset_id)
        if preset is None:
            return
        self._params = preset.params
        self.control_panel.set_params(self._params, preset_id=preset.id)
        self._schedule_processing(immediate=True)

    def reset_params(self) -> None:
        """Reset contour parameters to the default preset."""
        self.apply_preset(PRESETS[0].id)

    def set_tool_mode(self, mode: ToolMode) -> None:
        """Switch the active tool on the canvas and synchronize toolbar actions."""
        if mode == ToolMode.CROP and self._working_rgb is None:
            mode = ToolMode.PAN

        self.canvas.set_tool_mode(mode)
        self.tool_pan_action.setChecked(mode == ToolMode.PAN)
        self.tool_eraser_action.setChecked(mode == ToolMode.ERASER)
        self.tool_crop_action.setChecked(mode == ToolMode.CROP)
        self._update_action_states()

    def rotate_image(self, steps_cw: int) -> None:
        """Rotate the working image by 90 * steps_cw degrees clockwise."""
        if self._source_rgb is None:
            return
        self._transform = rotate_transform_cw(self._transform, steps_cw)
        self._eraser_strokes = transform_strokes_rotate_cw(self._eraser_strokes, steps_cw)
        self._redo_strokes = transform_strokes_rotate_cw(self._redo_strokes, steps_cw)
        self._rebuild_working_image(reset_view=True)

    def flip_image(self, *, horizontal: bool = False, vertical: bool = False) -> None:
        """Flip the working image horizontally and/or vertically."""
        if self._source_rgb is None:
            return
        self._transform = flip_transform(
            self._transform,
            horizontal=horizontal,
            vertical=vertical,
        )
        self._eraser_strokes = transform_strokes_flip(
            self._eraser_strokes,
            horizontal=horizontal,
            vertical=vertical,
        )
        self._redo_strokes = transform_strokes_flip(
            self._redo_strokes,
            horizontal=horizontal,
            vertical=vertical,
        )
        self._rebuild_working_image(reset_view=False)

    def reset_crop(self) -> None:
        """Restore the full uncropped image while keeping current orientation."""
        if self._source_rgb is None or self._transform.crop_rect is None:
            return
        old_crop = self._transform.crop_rect.clamped()
        self._eraser_strokes = self._unmap_strokes_from_crop(self._eraser_strokes, old_crop)
        self._redo_strokes = self._unmap_strokes_from_crop(self._redo_strokes, old_crop)
        self._transform = TransformState(
            rotation_deg=self._transform.rotation_deg,
            flip_horizontal=self._transform.flip_horizontal,
            flip_vertical=self._transform.flip_vertical,
            crop_rect=None,
        )
        self.set_tool_mode(ToolMode.PAN)
        self._rebuild_working_image(reset_view=True)

    def undo_eraser(self) -> None:
        """Undo the most recent eraser stroke."""
        if not self._eraser_strokes:
            return
        self._redo_strokes.append(self._eraser_strokes.pop())
        self._recomposite_eraser_strokes()

    def redo_eraser(self) -> None:
        """Redo the most recently undone eraser stroke."""
        if not self._redo_strokes:
            return
        self._eraser_strokes.append(self._redo_strokes.pop())
        self._recomposite_eraser_strokes()

    def clear_eraser_strokes(self) -> None:
        """Remove all eraser strokes from the current template."""
        if not self._eraser_strokes:
            return
        self._eraser_strokes.clear()
        self._redo_strokes.clear()
        self._recomposite_eraser_strokes()

    def toggle_theme(self) -> None:
        """Switch between Dark and Light themes."""
        next_theme = ThemeMode.LIGHT if self._theme == ThemeMode.DARK else ThemeMode.DARK
        self._apply_theme(next_theme)

    def toggle_fullscreen(self) -> None:
        """Toggle between windowed and fullscreen mode."""
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _apply_theme(self, theme: ThemeMode) -> None:
        self._theme = theme
        self.setStyleSheet(get_stylesheet(theme))
        self.canvas.set_theme(theme)
        self.theme_action.setChecked(theme == ThemeMode.DARK)

    def _on_params_changed(self, params: TemplateParams) -> None:
        self._params = params
        self._schedule_processing(immediate=False)

    def _on_crop_aspect_changed(self, aspect: CropAspectMode) -> None:
        self.canvas.set_crop_aspect_mode(aspect)

    def _apply_active_crop(self) -> None:
        if self.canvas.tool_mode() != ToolMode.CROP:
            return
        self._on_crop_confirmed(self.canvas.active_crop_rect())

    def _on_crop_confirmed(self, sub_rect: CropRect) -> None:
        if self._source_rgb is None:
            return
        if self._transform.crop_rect is None:
            new_crop = sub_rect.clamped()
        else:
            new_crop = self._transform.crop_rect.compose_subrect(sub_rect)

        self._eraser_strokes = transform_strokes_crop(self._eraser_strokes, sub_rect)
        self._redo_strokes = transform_strokes_crop(self._redo_strokes, sub_rect)
        self._transform = TransformState(
            rotation_deg=self._transform.rotation_deg,
            flip_horizontal=self._transform.flip_horizontal,
            flip_vertical=self._transform.flip_vertical,
            crop_rect=None if new_crop.is_full() else new_crop,
        )
        self.set_tool_mode(ToolMode.PAN)
        self._rebuild_working_image(reset_view=True)

    def _on_crop_cancelled(self) -> None:
        self.set_tool_mode(ToolMode.PAN)

    def _on_stroke_completed(self, stroke: EraserStroke) -> None:
        self._eraser_strokes.append(stroke)
        self._redo_strokes.clear()
        self._recomposite_eraser_strokes()

    def _on_zoom_changed(self, zoom: float) -> None:
        self._status_zoom_label.setText(f"{round(zoom * 100)} %")

    def _rebuild_working_image(self, *, reset_view: bool) -> None:
        if self._source_rgb is None:
            return
        self._working_rgb = apply_transform(self._source_rgb, self._transform)
        self._base_template_gray = None
        self._final_template_gray = None
        orig_qimg = numpy_rgb_to_qimage(self._working_rgb)
        self.canvas.set_images(orig_qimg, None, reset_view=reset_view)
        self._update_action_states()
        self._update_file_status()
        self._schedule_processing(immediate=True)

    def _schedule_processing(self, *, immediate: bool) -> None:
        if self._working_rgb is None:
            return
        if immediate:
            self._debounce_timer.stop()
            self._dispatch_processing()
        else:
            self._debounce_timer.start()

    def _dispatch_processing(self) -> None:
        if self._working_rgb is None:
            return
        self._request_id += 1
        self._worker.set_latest_request_id(self._request_id)
        self._status_state_label.setText("Verarbeite...")
        self._process_requested.emit(self._request_id, self._working_rgb, self._params)

    def _on_worker_result(self, request_id: int, base_template_gray: object) -> None:
        if request_id != self._request_id or self._working_rgb is None:
            return
        if not isinstance(base_template_gray, np.ndarray):
            return
        self._base_template_gray = base_template_gray
        self._recomposite_eraser_strokes()
        self._status_state_label.setText("Bereit")

    def _on_worker_error(self, request_id: int, message: str) -> None:
        if request_id != self._request_id:
            return
        self._status_state_label.setText("Fehler bei der Verarbeitung")
        QMessageBox.critical(
            self,
            "Verarbeitungsfehler",
            f"Die Vorlage konnte nicht berechnet werden:\n{message}",
        )

    def _recomposite_eraser_strokes(self) -> None:
        if self._base_template_gray is not None:
            self._final_template_gray = apply_eraser_strokes(
                self._base_template_gray,
                self._eraser_strokes,
            )
            self.canvas.set_template_image(numpy_gray_to_qimage(self._final_template_gray))
        self._update_action_states()

    def _update_action_states(self) -> None:
        has_image = self._working_rgb is not None
        has_crop = self._transform.crop_rect is not None and not self._transform.crop_rect.is_full()
        in_crop = self.canvas.tool_mode() == ToolMode.CROP

        for action in (
            self.export_png_action,
            self.export_pdf_action,
            self.print_action,
            self.tool_pan_action,
            self.tool_eraser_action,
            self.tool_crop_action,
            self.rotate_left_action,
            self.rotate_right_action,
            self.flip_h_action,
            self.flip_v_action,
            self.fit_view_action,
            self.actual_size_action,
            self.zoom_in_action,
            self.zoom_out_action,
        ):
            action.setEnabled(has_image)

        self.undo_action.setEnabled(has_image and len(self._eraser_strokes) > 0)
        self.redo_action.setEnabled(has_image and len(self._redo_strokes) > 0)
        self.reset_crop_action.setEnabled(has_image and has_crop)

        self.control_panel.set_stroke_count(len(self._eraser_strokes))
        self.control_panel.set_crop_state(in_crop_mode=in_crop, has_crop=has_crop)

    def _update_file_status(self) -> None:
        if self._source_path is None or self._working_rgb is None:
            self._status_file_label.setText("Kein Bild geladen")
            return
        h, w = self._working_rgb.shape[:2]
        self._status_file_label.setText(f"{self._source_path.name}  ({w} × {h} px)")

    def _suggested_export_name(self, suffix: str) -> str:
        stem = self._source_path.stem if self._source_path is not None else "vorlage"
        return f"{stem}_vorlage{suffix}"

    @staticmethod
    def _unmap_strokes_from_crop(
        strokes: list[EraserStroke],
        crop: CropRect,
    ) -> list[EraserStroke]:
        scale_r = min(crop.width, crop.height)
        return [
            EraserStroke(
                points=tuple(
                    (crop.x + px * crop.width, crop.y + py * crop.height)
                    for px, py in stroke.points
                ),
                radius=stroke.radius * scale_r,
            )
            for stroke in strokes
        ]

    def _show_help_dialog(self) -> None:
        QMessageBox.information(
            self,
            "Bedienungshinweise",
            "1. Bild über „Bild öffnen“ oder per Drag & Drop laden.\n"
            "2. Optional zuschneiden, drehen oder spiegeln (Enter bestätigt Zuschnitt, Esc bricht ab).\n"
            "3. Preset wählen oder Kontur-Regler live anpassen.\n"
            "4. Störende Linien mit dem Radierer entfernen (Umschalt + Mausrad ändert Pinselgröße, Strg+Z macht rückgängig).\n"
            "5. Vorlage als PNG, A4-PDF speichern oder direkt drucken.\n\n"
            "Tipp: Eine Linienhelligkeit von 30–50 % ergibt dezente graue Linien zum leichten Abpausen.",
        )

    def _show_about_dialog(self) -> None:
        QMessageBox.about(
            self,
            "Über StrichCode",
            "<h3>StrichCode</h3>"
            "<p>Offline-Werkzeug zum Erstellen vereinfachter, proportionsgetreuer "
            "Abpausvorlagen aus Fotos und Bildern.</p>"
            "<p>Version 0.1.0</p>",
        )

    def _load_theme_setting(self) -> ThemeMode:
        raw = self._settings.value("ui/theme", ThemeMode.DARK.value)
        try:
            return ThemeMode(str(raw))
        except ValueError:
            return ThemeMode.DARK

    def _load_last_dir_setting(self) -> Path:
        raw = self._settings.value("paths/last_dir", "")
        if isinstance(raw, str) and raw:
            p = Path(raw)
            if p.exists():
                return p
        return Path.home()

    def _restore_window_geometry(self) -> None:
        geometry = self._settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        state = self._settings.value("window/state")
        if state is not None:
            self.restoreState(state)

    def _save_settings(self) -> None:
        self._settings.setValue("window/geometry", self.saveGeometry())
        self._settings.setValue("window/state", self.saveState())
        self._settings.setValue("ui/theme", self._theme.value)
        self._settings.setValue("paths/last_dir", str(self._last_dir))
        self._settings.sync()

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self.fullscreen_action.setChecked(self.isFullScreen())
        super().changeEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._debounce_timer.stop()
        self._save_settings()
        self._worker_thread.quit()
        self._worker_thread.wait(5000)
        super().closeEvent(event)
