"""Right-hand control panel sidebar for presets, filters, tools, view, and export."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.core.models import PageOrientation, ProcessingMethod, TemplateParams
from src.core.presets import PRESETS, get_preset_by_id
from src.ui.canvas import CropAspectMode, ViewMode


class ControlPanel(QScrollArea):
    """Scrollable sidebar containing all template, tool, view, and export controls."""

    preset_selected = Signal(str)
    params_changed = Signal(object)
    reset_params_requested = Signal()
    brush_radius_changed = Signal(float)
    clear_strokes_requested = Signal()
    crop_aspect_changed = Signal(object)
    crop_apply_requested = Signal()
    crop_cancel_requested = Signal()
    crop_reset_requested = Signal()
    view_mode_changed = Signal(object)
    overlay_opacity_changed = Signal(float)
    export_png_requested = Signal()
    export_pdf_requested = Signal()
    print_requested = Signal()

    CUSTOM_PRESET_DATA = "__custom__"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(310)
        self.setMaximumWidth(400)

        self._updating_ui = False
        self._has_image = False

        container = QWidget()
        self.setWidget(container)
        root = QVBoxLayout(container)
        root.setContentsMargins(10, 10, 10, 12)
        root.setSpacing(10)

        self._build_preset_group(root)
        self._build_contour_group(root)
        self._build_tools_group(root)
        self._build_view_group(root)
        self._build_export_group(root)
        root.addStretch(1)

        self.set_has_image(False)
        self.set_crop_state(in_crop_mode=False, has_crop=False)
        self.set_stroke_count(0)

    def _build_preset_group(self, root: QVBoxLayout) -> None:
        group = QGroupBox("Vorlage (Presets)")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        row = QHBoxLayout()
        self.preset_combo = QComboBox()
        for preset in PRESETS:
            self.preset_combo.addItem(preset.name, preset.id)
        self.preset_combo.addItem("Benutzerdefiniert", self.CUSTOM_PRESET_DATA)
        self.preset_combo.currentIndexChanged.connect(self._on_preset_combo_changed)

        self.reset_btn = QPushButton("Standard")
        self.reset_btn.setToolTip("Einstellungen auf Standardwerte zurücksetzen")
        self.reset_btn.clicked.connect(self.reset_params_requested.emit)

        row.addWidget(self.preset_combo, stretch=1)
        row.addWidget(self.reset_btn)
        layout.addLayout(row)

        self.preset_desc_label = QLabel(PRESETS[0].description)
        self.preset_desc_label.setProperty("muted", True)
        self.preset_desc_label.setWordWrap(True)
        layout.addWidget(self.preset_desc_label)

        root.addWidget(group)

    def _build_contour_group(self, root: QVBoxLayout) -> None:
        group = QGroupBox("Kontur-Einstellungen")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        method_row = QHBoxLayout()
        method_row.addWidget(QLabel("Verfahren"))
        self.method_combo = QComboBox()
        for method in ProcessingMethod:
            self.method_combo.addItem(method.label, method)
        self.method_combo.currentIndexChanged.connect(self._on_param_control_changed)
        method_row.addWidget(self.method_combo, stretch=1)
        layout.addLayout(method_row)

        self.simplification_slider, self.simplification_val = self._create_slider_row(
            layout,
            "Vereinfachung",
            0,
            100,
            45,
            tooltip="Glättet feine Texturen und Hintergründe vor der Konturerkennung.",
        )
        self.detail_slider, self.detail_val = self._create_slider_row(
            layout,
            "Detailgrad",
            0,
            100,
            50,
            tooltip="Steuert, wie viele feine Binnenlinien und Kanten erkannt werden.",
        )
        self.noise_slider, self.noise_val = self._create_slider_row(
            layout,
            "Störpunkte entfernen",
            0,
            100,
            35,
            tooltip="Entfernt kleine isolierte Punkte und Restrauschen.",
        )
        self.thickness_slider, self.thickness_val = self._create_slider_row(
            layout,
            "Linienstärke",
            1,
            5,
            2,
            tooltip="Dicke der gezeichneten Konturlinien.",
        )
        self.darkness_slider, self.darkness_val = self._create_slider_row(
            layout,
            "Linienhelligkeit",
            10,
            100,
            85,
            suffix=" %",
            tooltip="100 % = Tiefschwarz, 30–50 % = dezentes Grau zum leichteren Abpausen.",
        )

        root.addWidget(group)

    def _build_tools_group(self, root: QVBoxLayout) -> None:
        group = QGroupBox("Werkzeuge")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        self.brush_slider, self.brush_val = self._create_slider_row(
            layout,
            "Radierer-Größe",
            5,
            150,
            25,
            tooltip="Größe des Radierpinsels (auch per Umschalt + Mausrad anpassbar).",
            connect_params=False,
        )
        self.brush_slider.valueChanged.connect(self._on_brush_slider_changed)

        self.clear_strokes_btn = QPushButton("Radierungen löschen (0)")
        self.clear_strokes_btn.clicked.connect(self.clear_strokes_requested.emit)
        layout.addWidget(self.clear_strokes_btn)

        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(separator)

        aspect_row = QHBoxLayout()
        aspect_row.addWidget(QLabel("Zuschnitt-Format"))
        self.crop_aspect_combo = QComboBox()
        for aspect in CropAspectMode:
            self.crop_aspect_combo.addItem(aspect.label, aspect)
        self.crop_aspect_combo.currentIndexChanged.connect(self._on_crop_aspect_changed)
        aspect_row.addWidget(self.crop_aspect_combo, stretch=1)
        layout.addLayout(aspect_row)

        crop_btn_row = QHBoxLayout()
        self.crop_apply_btn = QPushButton("Zuschnitt anwenden")
        self.crop_apply_btn.setProperty("primary", True)
        self.crop_apply_btn.clicked.connect(self.crop_apply_requested.emit)

        self.crop_cancel_btn = QPushButton("Abbrechen")
        self.crop_cancel_btn.clicked.connect(self.crop_cancel_requested.emit)

        crop_btn_row.addWidget(self.crop_apply_btn, stretch=1)
        crop_btn_row.addWidget(self.crop_cancel_btn)
        layout.addLayout(crop_btn_row)

        self.crop_reset_btn = QPushButton("Zuschnitt zurücksetzen")
        self.crop_reset_btn.clicked.connect(self.crop_reset_requested.emit)
        layout.addWidget(self.crop_reset_btn)

        root.addWidget(group)

    def _build_view_group(self, root: QVBoxLayout) -> None:
        group = QGroupBox("Ansicht")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Darstellung"))
        self.view_combo = QComboBox()
        for mode in ViewMode:
            self.view_combo.addItem(mode.label, mode)
        self.view_combo.currentIndexChanged.connect(self._on_view_combo_changed)
        mode_row.addWidget(self.view_combo, stretch=1)
        layout.addLayout(mode_row)

        self.opacity_slider, self.opacity_val = self._create_slider_row(
            layout,
            "Original-Deckkraft",
            0,
            100,
            35,
            suffix=" %",
            tooltip="Sichtbarkeit des Originals im Überlagerungsmodus.",
            connect_params=False,
        )
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider_changed)
        self.opacity_slider.setEnabled(False)

        root.addWidget(group)

    def _build_export_group(self, root: QVBoxLayout) -> None:
        group = QGroupBox("Export & Druck")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        orient_row = QHBoxLayout()
        orient_row.addWidget(QLabel("Ausrichtung (A4)"))
        self.orientation_combo = QComboBox()
        for orient in PageOrientation:
            self.orientation_combo.addItem(orient.label, orient)
        orient_row.addWidget(self.orientation_combo, stretch=1)
        layout.addLayout(orient_row)

        margin_row = QHBoxLayout()
        margin_row.addWidget(QLabel("Seitenrand"))
        self.margin_spin = QSpinBox()
        self.margin_spin.setRange(0, 40)
        self.margin_spin.setValue(10)
        self.margin_spin.setSuffix(" mm")
        margin_row.addWidget(self.margin_spin, stretch=1)
        layout.addLayout(margin_row)

        self.export_png_btn = QPushButton("Als PNG speichern")
        self.export_png_btn.setProperty("primary", True)
        self.export_png_btn.clicked.connect(self.export_png_requested.emit)
        layout.addWidget(self.export_png_btn)

        self.export_pdf_btn = QPushButton("Als PDF speichern (A4)")
        self.export_pdf_btn.clicked.connect(self.export_pdf_requested.emit)
        layout.addWidget(self.export_pdf_btn)

        self.print_btn = QPushButton("Drucken...")
        self.print_btn.clicked.connect(self.print_requested.emit)
        layout.addWidget(self.print_btn)

        root.addWidget(group)

    def _create_slider_row(
        self,
        parent_layout: QVBoxLayout,
        title: str,
        minimum: int,
        maximum: int,
        default: int,
        *,
        suffix: str = "",
        tooltip: str = "",
        connect_params: bool = True,
    ) -> tuple[QSlider, QLabel]:
        header = QHBoxLayout()
        name_lbl = QLabel(title)
        val_lbl = QLabel(f"{default}{suffix}")
        val_lbl.setProperty("muted", True)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(name_lbl)
        header.addWidget(val_lbl)
        parent_layout.addLayout(header)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(default)
        if tooltip:
            name_lbl.setToolTip(tooltip)
            slider.setToolTip(tooltip)

        slider.valueChanged.connect(lambda v, lbl=val_lbl, sfx=suffix: lbl.setText(f"{v}{sfx}"))
        if connect_params:
            slider.valueChanged.connect(self._on_param_control_changed)
        parent_layout.addWidget(slider)
        return slider, val_lbl

    def set_has_image(self, has_image: bool) -> None:
        """Enable or disable document-dependent controls."""
        self._has_image = has_image
        for widget in (
            self.preset_combo,
            self.reset_btn,
            self.method_combo,
            self.simplification_slider,
            self.detail_slider,
            self.noise_slider,
            self.thickness_slider,
            self.darkness_slider,
            self.brush_slider,
            self.crop_aspect_combo,
            self.view_combo,
            self.orientation_combo,
            self.margin_spin,
            self.export_png_btn,
            self.export_pdf_btn,
            self.print_btn,
        ):
            widget.setEnabled(has_image)
        self._update_overlay_slider_enabled()

    def set_params(self, params: TemplateParams, preset_id: str | None = None) -> None:
        """Synchronize UI sliders and method combo with the provided TemplateParams."""
        self._updating_ui = True
        try:
            method_idx = self.method_combo.findData(params.method)
            if method_idx >= 0:
                self.method_combo.setCurrentIndex(method_idx)
            self.simplification_slider.setValue(params.simplification)
            self.detail_slider.setValue(params.detail)
            self.noise_slider.setValue(params.noise_reduction)
            self.thickness_slider.setValue(params.line_thickness)
            self.darkness_slider.setValue(params.line_darkness)

            matched_preset = get_preset_by_id(preset_id) if preset_id else None
            if matched_preset is None:
                for p in PRESETS:
                    if p.params == params:
                        matched_preset = p
                        break

            if matched_preset is not None:
                idx = self.preset_combo.findData(matched_preset.id)
                if idx >= 0:
                    self.preset_combo.setCurrentIndex(idx)
                self.preset_desc_label.setText(matched_preset.description)
            else:
                idx = self.preset_combo.findData(self.CUSTOM_PRESET_DATA)
                if idx >= 0:
                    self.preset_combo.setCurrentIndex(idx)
                self.preset_desc_label.setText("Individuell angepasste Kontur-Einstellungen.")
        finally:
            self._updating_ui = False

    def current_params(self) -> TemplateParams:
        """Build a TemplateParams snapshot from the current UI controls."""
        method = self.method_combo.currentData()
        if not isinstance(method, ProcessingMethod):
            method = ProcessingMethod.LINE_ART
        return TemplateParams(
            method=method,
            simplification=self.simplification_slider.value(),
            detail=self.detail_slider.value(),
            noise_reduction=self.noise_slider.value(),
            line_thickness=self.thickness_slider.value(),
            line_darkness=self.darkness_slider.value(),
        )

    def set_stroke_count(self, count: int) -> None:
        """Update the eraser stroke counter button text and enabled state."""
        self.clear_strokes_btn.setText(f"Radierungen löschen ({count})")
        self.clear_strokes_btn.setEnabled(self._has_image and count > 0)

    def set_crop_state(self, *, in_crop_mode: bool, has_crop: bool) -> None:
        """Update visibility and enabled state of crop action buttons."""
        self.crop_apply_btn.setVisible(in_crop_mode)
        self.crop_cancel_btn.setVisible(in_crop_mode)
        self.crop_apply_btn.setEnabled(self._has_image and in_crop_mode)
        self.crop_cancel_btn.setEnabled(self._has_image and in_crop_mode)
        self.crop_reset_btn.setEnabled(self._has_image and has_crop)

    def adjust_brush_size(self, delta: int) -> None:
        """Adjust eraser brush slider by delta steps."""
        new_val = max(
            self.brush_slider.minimum(),
            min(self.brush_slider.maximum(), self.brush_slider.value() + delta),
        )
        self.brush_slider.setValue(new_val)

    def set_view_mode(self, mode: ViewMode) -> None:
        """Select the specified ViewMode in the view dropdown."""
        idx = self.view_combo.findData(mode)
        if idx >= 0:
            self._updating_ui = True
            try:
                self.view_combo.setCurrentIndex(idx)
            finally:
                self._updating_ui = False
        self._update_overlay_slider_enabled()

    def selected_orientation(self) -> PageOrientation:
        """Return the selected PDF/print page orientation."""
        data = self.orientation_combo.currentData()
        return data if isinstance(data, PageOrientation) else PageOrientation.AUTO

    def selected_margin_mm(self) -> int:
        """Return the selected page margin in millimeters."""
        return self.margin_spin.value()

    def _update_overlay_slider_enabled(self) -> None:
        is_overlay = self.view_combo.currentData() == ViewMode.OVERLAY
        self.opacity_slider.setEnabled(self._has_image and is_overlay)

    def _on_preset_combo_changed(self) -> None:
        if self._updating_ui:
            return
        preset_id = self.preset_combo.currentData()
        if not isinstance(preset_id, str) or preset_id == self.CUSTOM_PRESET_DATA:
            return
        preset = get_preset_by_id(preset_id)
        if preset is not None:
            self.preset_desc_label.setText(preset.description)
            self.preset_selected.emit(preset_id)

    def _on_param_control_changed(self) -> None:
        if self._updating_ui:
            return
        params = self.current_params()
        self._updating_ui = True
        try:
            matched = next((p for p in PRESETS if p.params == params), None)
            if matched is not None:
                idx = self.preset_combo.findData(matched.id)
                if idx >= 0:
                    self.preset_combo.setCurrentIndex(idx)
                self.preset_desc_label.setText(matched.description)
            else:
                idx = self.preset_combo.findData(self.CUSTOM_PRESET_DATA)
                if idx >= 0:
                    self.preset_combo.setCurrentIndex(idx)
                self.preset_desc_label.setText("Individuell angepasste Kontur-Einstellungen.")
        finally:
            self._updating_ui = False
        self.params_changed.emit(params)

    def _on_brush_slider_changed(self, value: int) -> None:
        self.brush_radius_changed.emit(value / 1000.0)

    def _on_crop_aspect_changed(self) -> None:
        data = self.crop_aspect_combo.currentData()
        if isinstance(data, CropAspectMode):
            self.crop_aspect_changed.emit(data)

    def _on_view_combo_changed(self) -> None:
        self._update_overlay_slider_enabled()
        if self._updating_ui:
            return
        data = self.view_combo.currentData()
        if isinstance(data, ViewMode):
            self.view_mode_changed.emit(data)

    def _on_opacity_slider_changed(self, value: int) -> None:
        self.overlay_opacity_changed.emit(value / 100.0)
