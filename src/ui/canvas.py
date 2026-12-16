"""Interactive canvas widget supporting zoom, pan, view modes, crop, and eraser."""

import math
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QPushButton, QWidget

from src.core.image_io import is_supported_image_path
from src.core.models import CropRect, EraserStroke
from src.ui.themes import ThemeMode, get_canvas_palette


class ToolMode(StrEnum):
    """Active mouse interaction tool on the canvas."""

    PAN = "pan"
    CROP = "crop"
    ERASER = "eraser"


class ViewMode(StrEnum):
    """Visual comparison modes on the canvas."""

    TEMPLATE = "template"
    ORIGINAL = "original"
    OVERLAY = "overlay"
    SPLIT = "split"

    @property
    def label(self) -> str:
        """Return the German display label for the UI."""
        labels = {
            ViewMode.TEMPLATE: "Vorlage",
            ViewMode.ORIGINAL: "Original",
            ViewMode.OVERLAY: "Überlagerung",
            ViewMode.SPLIT: "Geteilte Ansicht",
        }
        return labels[self]


class CropAspectMode(StrEnum):
    """Aspect ratio constraint options for the interactive crop tool."""

    FREE = "free"
    A4_PORTRAIT = "a4_portrait"
    A4_LANDSCAPE = "a4_landscape"
    SQUARE = "square"

    @property
    def label(self) -> str:
        """Return the German display label for the UI."""
        labels = {
            CropAspectMode.FREE: "Frei",
            CropAspectMode.A4_PORTRAIT: "A4 Hochformat",
            CropAspectMode.A4_LANDSCAPE: "A4 Querformat",
            CropAspectMode.SQUARE: "Quadrat (1:1)",
        }
        return labels[self]

    @property
    def ratio(self) -> float | None:
        """Return target width/height ratio, or None for freeform."""
        if self == CropAspectMode.A4_PORTRAIT:
            return 1.0 / math.sqrt(2.0)
        if self == CropAspectMode.A4_LANDSCAPE:
            return math.sqrt(2.0)
        if self == CropAspectMode.SQUARE:
            return 1.0
        return None


class TemplateCanvas(QWidget):
    """Interactive viewport displaying original/template images with tools."""

    file_dropped = Signal(Path)
    zoom_changed = Signal(float)
    stroke_completed = Signal(object)
    crop_changed = Signal(object)
    crop_confirmed = Signal(object)
    crop_cancelled = Signal()
    open_file_requested = Signal()
    brush_size_delta = Signal(int)

    MIN_ZOOM = 0.1
    MAX_ZOOM = 8.0
    HANDLE_RADIUS_PX = 7.0
    MIN_CROP_NORM = 0.02

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(360, 320)

        self._theme = ThemeMode.DARK
        self._palette = get_canvas_palette(self._theme)

        self._original_pixmap: QPixmap | None = None
        self._template_pixmap: QPixmap | None = None

        self._tool_mode = ToolMode.PAN
        self._view_mode = ViewMode.TEMPLATE
        self._overlay_opacity = 0.35
        self._split_pos = 0.5

        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._fit_on_next_image = True

        self._drag_active_drop = False
        self._panning = False
        self._last_mouse_pos = QPointF()
        self._dragging_split = False

        # Eraser state
        self._brush_radius_norm = 0.025
        self._erasing = False
        self._active_stroke_points: list[tuple[float, float]] = []
        self._cursor_pos: QPointF | None = None

        # Crop state
        self._crop_aspect = CropAspectMode.FREE
        self._crop_rect = CropRect(0.0, 0.0, 1.0, 1.0)
        self._crop_drag_mode: str | None = None
        self._crop_drag_start_norm = QPointF()
        self._crop_drag_start_rect = self._crop_rect

        # Empty-state action button
        self._empty_open_btn = QPushButton("Bild öffnen...", self)
        self._empty_open_btn.setProperty("primary", True)
        self._empty_open_btn.clicked.connect(self.open_file_requested.emit)
        self._position_empty_button()

    def set_theme(self, theme: ThemeMode) -> None:
        """Update canvas colors to match the selected theme."""
        self._theme = theme
        self._palette = get_canvas_palette(theme)
        self.update()

    def has_image(self) -> bool:
        """Return True if an original image is currently loaded."""
        return self._original_pixmap is not None and not self._original_pixmap.isNull()

    def set_images(
        self,
        original_image: QImage | None,
        template_image: QImage | None,
        *,
        reset_view: bool = False,
    ) -> None:
        """Set the displayed original and template QImages."""
        had_image = self.has_image()
        self._original_pixmap = (
            QPixmap.fromImage(original_image) if original_image is not None else None
        )
        self._template_pixmap = (
            QPixmap.fromImage(template_image) if template_image is not None else None
        )
        self._empty_open_btn.setVisible(not self.has_image())
        if reset_view or (not had_image and self.has_image()) or self._fit_on_next_image:
            self._fit_on_next_image = False
            self.fit_to_view()
        else:
            self.update()

    def set_template_image(self, template_image: QImage | None) -> None:
        """Update only the processed template image without altering zoom or pan."""
        self._template_pixmap = (
            QPixmap.fromImage(template_image) if template_image is not None else None
        )
        self.update()

    def clear_images(self) -> None:
        """Clear displayed images and show the empty dropzone."""
        self._original_pixmap = None
        self._template_pixmap = None
        self._active_stroke_points.clear()
        self._erasing = False
        self._crop_drag_mode = None
        self._fit_on_next_image = True
        self._empty_open_btn.setVisible(True)
        self.update()

    def set_tool_mode(self, mode: ToolMode) -> None:
        """Switch the active interactive tool mode."""
        self._tool_mode = mode
        self._erasing = False
        self._active_stroke_points.clear()
        self._crop_drag_mode = None
        if mode == ToolMode.CROP:
            self._crop_rect = self._fit_aspect_rect(CropRect(0.05, 0.05, 0.9, 0.9))
            self.crop_changed.emit(self._crop_rect)
            self.setFocus()
        self._update_cursor()
        self.update()

    def tool_mode(self) -> ToolMode:
        """Return the current interactive tool mode."""
        return self._tool_mode

    def set_view_mode(self, mode: ViewMode) -> None:
        """Switch the displayed comparison mode."""
        self._view_mode = mode
        self.update()

    def view_mode(self) -> ViewMode:
        """Return the current comparison mode."""
        return self._view_mode

    def set_overlay_opacity(self, opacity: float) -> None:
        """Set original image opacity (0.0 - 1.0) in overlay view mode."""
        self._overlay_opacity = max(0.0, min(1.0, opacity))
        if self._view_mode == ViewMode.OVERLAY:
            self.update()

    def set_brush_radius_norm(self, radius_norm: float) -> None:
        """Set normalized eraser brush radius."""
        self._brush_radius_norm = max(0.004, min(0.2, radius_norm))
        self.update()

    def set_crop_aspect_mode(self, aspect: CropAspectMode) -> None:
        """Set crop aspect constraint and adjust active crop rectangle."""
        self._crop_aspect = aspect
        if self._tool_mode == ToolMode.CROP and self.has_image():
            self._crop_rect = self._fit_aspect_rect(self._crop_rect)
            self.crop_changed.emit(self._crop_rect)
            self.update()

    def active_crop_rect(self) -> CropRect:
        """Return the current normalized crop rectangle."""
        return self._crop_rect

    def fit_to_view(self) -> None:
        """Zoom and center the image to fit comfortably inside the viewport."""
        if not self.has_image() or self._original_pixmap is None:
            self._zoom = 1.0
            self._pan = QPointF(0.0, 0.0)
            self.zoom_changed.emit(self._zoom)
            self.update()
            return

        img_w = self._original_pixmap.width()
        img_h = self._original_pixmap.height()
        avail_w = max(40.0, float(self.width()) - 48.0)
        avail_h = max(40.0, float(self.height()) - 48.0)
        fit_zoom = min(avail_w / img_w, avail_h / img_h)
        self._zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, fit_zoom))
        self._pan = QPointF(0.0, 0.0)
        self.zoom_changed.emit(self._zoom)
        self.update()

    def zoom_actual(self) -> None:
        """Reset zoom to 100% and center the image."""
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self.zoom_changed.emit(self._zoom)
        self.update()

    def zoom_in(self) -> None:
        """Zoom in around the viewport center."""
        self._zoom_at(QPointF(self.width() / 2.0, self.height() / 2.0), 1.25)

    def zoom_out(self) -> None:
        """Zoom out around the viewport center."""
        self._zoom_at(QPointF(self.width() / 2.0, self.height() / 2.0), 0.8)

    def _zoom_at(self, anchor_pos: QPointF, factor: float) -> None:
        if not self.has_image() or self._original_pixmap is None:
            return
        old_zoom = self._zoom
        new_zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, old_zoom * factor))
        if abs(new_zoom - old_zoom) < 1e-5:
            return

        rect = self._image_display_rect()
        img_w = float(self._original_pixmap.width())
        img_h = float(self._original_pixmap.height())
        img_x = (anchor_pos.x() - rect.left()) / old_zoom
        img_y = (anchor_pos.y() - rect.top()) / old_zoom

        new_center = anchor_pos - QPointF(
            (img_x - img_w / 2.0) * new_zoom,
            (img_y - img_h / 2.0) * new_zoom,
        )
        self._zoom = new_zoom
        self._pan = new_center - QPointF(self.width() / 2.0, self.height() / 2.0)
        self.zoom_changed.emit(self._zoom)
        self.update()

    def _image_display_rect(self) -> QRectF:
        if self._original_pixmap is None or self._original_pixmap.isNull():
            return QRectF()
        img_w = self._original_pixmap.width() * self._zoom
        img_h = self._original_pixmap.height() * self._zoom
        cx = self.width() / 2.0 + self._pan.x()
        cy = self.height() / 2.0 + self._pan.y()
        return QRectF(cx - img_w / 2.0, cy - img_h / 2.0, img_w, img_h)

    def _widget_to_norm(self, pos: QPointF, *, clamp: bool = True) -> tuple[float, float]:
        rect = self._image_display_rect()
        if rect.width() <= 0 or rect.height() <= 0:
            return (0.0, 0.0)
        nx = (pos.x() - rect.left()) / rect.width()
        ny = (pos.y() - rect.top()) / rect.height()
        if clamp:
            nx = max(0.0, min(1.0, nx))
            ny = max(0.0, min(1.0, ny))
        return (nx, ny)

    def _crop_widget_rect(self) -> QRectF:
        img_rect = self._image_display_rect()
        c = self._crop_rect
        return QRectF(
            img_rect.left() + c.x * img_rect.width(),
            img_rect.top() + c.y * img_rect.height(),
            c.width * img_rect.width(),
            c.height * img_rect.height(),
        )

    def _fit_aspect_rect(self, rect: CropRect) -> CropRect:
        """Adjust rect centered on its midpoint to satisfy the active crop aspect ratio."""
        c = rect.clamped(min_size=self.MIN_CROP_NORM)
        ratio = self._crop_aspect.ratio
        if ratio is None or self._original_pixmap is None:
            return c

        img_w = float(self._original_pixmap.width())
        img_h = float(self._original_pixmap.height())
        if img_w <= 0 or img_h <= 0:
            return c

        # Normalized ratio = target_aspect * (img_h / img_w)
        norm_ratio = ratio * (img_h / img_w)
        cx = c.x + c.width / 2.0
        cy = c.y + c.height / 2.0

        w = c.width
        h = w / norm_ratio
        if h > c.height:
            h = c.height
            w = h * norm_ratio

        w = min(w, 1.0)
        h = w / norm_ratio
        if h > 1.0:
            h = 1.0
            w = h * norm_ratio

        x = max(0.0, min(1.0 - w, cx - w / 2.0))
        y = max(0.0, min(1.0 - h, cy - h / 2.0))
        return CropRect(x=x, y=y, width=w, height=h).clamped(min_size=self.MIN_CROP_NORM)

    def _crop_handle_positions(self, crop_px: QRectF) -> dict[str, QPointF]:
        cx = crop_px.center().x()
        cy = crop_px.center().y()
        return {
            "nw": crop_px.topLeft(),
            "ne": crop_px.topRight(),
            "sw": crop_px.bottomLeft(),
            "se": crop_px.bottomRight(),
            "n": QPointF(cx, crop_px.top()),
            "s": QPointF(cx, crop_px.bottom()),
            "w": QPointF(crop_px.left(), cy),
            "e": QPointF(crop_px.right(), cy),
        }

    def _hit_test_crop(self, pos: QPointF) -> str | None:
        crop_px = self._crop_widget_rect()
        threshold = self.HANDLE_RADIUS_PX + 5.0
        for name, pt in self._crop_handle_positions(crop_px).items():
            if math.hypot(pos.x() - pt.x(), pos.y() - pt.y()) <= threshold:
                return name
        if crop_px.contains(pos):
            return "move"
        if self._image_display_rect().contains(pos):
            return "new"
        return None

    def _split_line_x(self) -> float:
        rect = self._image_display_rect()
        return rect.left() + rect.width() * self._split_pos

    def _is_near_split_handle(self, pos: QPointF) -> bool:
        if self._view_mode != ViewMode.SPLIT or not self.has_image():
            return False
        rect = self._image_display_rect()
        sx = self._split_line_x()
        return abs(pos.x() - sx) <= 12.0 and rect.top() <= pos.y() <= rect.bottom()

    def _update_cursor(self, pos: QPointF | None = None) -> None:
        if self._panning:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if pos is not None and self._is_near_split_handle(pos):
            self.setCursor(Qt.CursorShape.SplitHCursor)
            return
        if self._tool_mode == ToolMode.ERASER:
            self.setCursor(Qt.CursorShape.CrossCursor)
            return
        if self._tool_mode == ToolMode.CROP and pos is not None and self.has_image():
            hit = self._hit_test_crop(pos)
            cursor_map = {
                "nw": Qt.CursorShape.SizeFDiagCursor,
                "se": Qt.CursorShape.SizeFDiagCursor,
                "ne": Qt.CursorShape.SizeBDiagCursor,
                "sw": Qt.CursorShape.SizeBDiagCursor,
                "n": Qt.CursorShape.SizeVerCursor,
                "s": Qt.CursorShape.SizeVerCursor,
                "w": Qt.CursorShape.SizeHorCursor,
                "e": Qt.CursorShape.SizeHorCursor,
                "move": Qt.CursorShape.SizeAllCursor,
                "new": Qt.CursorShape.CrossCursor,
            }
            self.setCursor(cursor_map.get(hit or "", Qt.CursorShape.ArrowCursor))
            return
        if self._tool_mode == ToolMode.PAN and self.has_image():
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def _position_empty_button(self) -> None:
        btn_size = self._empty_open_btn.sizeHint()
        x = (self.width() - btn_size.width()) // 2
        y = (self.height() // 2) + 34
        self._empty_open_btn.setGeometry(QRect(x, y, btn_size.width(), btn_size.height()))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_empty_button()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = event.mimeData().urls()
        if urls:
            path = Path(urls[0].toLocalFile())
            if is_supported_image_path(path):
                self._drag_active_drop = True
                event.acceptProposedAction()
                self.update()
                return
        event.ignore()

    def dragLeaveEvent(self, event: object) -> None:
        self._drag_active_drop = False
        self.update()

    def dropEvent(self, event: QDropEvent) -> None:
        self._drag_active_drop = False
        self.update()
        urls = event.mimeData().urls()
        if not urls:
            event.ignore()
            return
        path = Path(urls[0].toLocalFile())
        if is_supported_image_path(path):
            event.acceptProposedAction()
            self.file_dropped.emit(path)
            return
        event.ignore()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if not self.has_image():
            event.ignore()
            return
        delta_y = event.angleDelta().y()
        if delta_y == 0:
            return
        if (
            self._tool_mode == ToolMode.ERASER
            and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            step = 5 if delta_y > 0 else -5
            self.brush_size_delta.emit(step)
            event.accept()
            return
        factor = 1.15 if delta_y > 0 else 1.0 / 1.15
        self._zoom_at(event.position(), factor)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        self._cursor_pos = pos
        if not self.has_image():
            super().mousePressEvent(event)
            return

        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._panning = True
            self._last_mouse_pos = pos
            self._update_cursor(pos)
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            if self._is_near_split_handle(pos):
                self._dragging_split = True
                event.accept()
                return

            if self._tool_mode == ToolMode.PAN:
                self._panning = True
                self._last_mouse_pos = pos
                self._update_cursor(pos)
                event.accept()
                return

            if self._tool_mode == ToolMode.ERASER:
                rect = self._image_display_rect()
                if rect.contains(pos):
                    self._erasing = True
                    self._active_stroke_points = [self._widget_to_norm(pos)]
                    self.update()
                    event.accept()
                    return

            if self._tool_mode == ToolMode.CROP:
                hit = self._hit_test_crop(pos)
                if hit is not None:
                    self._crop_drag_mode = hit
                    nx, ny = self._widget_to_norm(pos)
                    self._crop_drag_start_norm = QPointF(nx, ny)
                    self._crop_drag_start_rect = self._crop_rect
                    if hit == "new":
                        self._crop_rect = CropRect(nx, ny, self.MIN_CROP_NORM, self.MIN_CROP_NORM)
                    event.accept()
                    return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        self._cursor_pos = pos

        if self._panning:
            delta = pos - self._last_mouse_pos
            self._pan += delta
            self._last_mouse_pos = pos
            self.update()
            event.accept()
            return

        if self._dragging_split:
            rect = self._image_display_rect()
            if rect.width() > 0:
                self._split_pos = max(0.05, min(0.95, (pos.x() - rect.left()) / rect.width()))
                self.update()
            event.accept()
            return

        if self._erasing:
            nx, ny = self._widget_to_norm(pos)
            if self._active_stroke_points:
                lx, ly = self._active_stroke_points[-1]
                if math.hypot(nx - lx, ny - ly) >= 0.0015:
                    self._active_stroke_points.append((nx, ny))
            else:
                self._active_stroke_points.append((nx, ny))
            self.update()
            event.accept()
            return

        if self._crop_drag_mode is not None:
            self._update_crop_drag(pos)
            event.accept()
            return

        self._update_cursor(pos)
        if self._tool_mode == ToolMode.ERASER and self.has_image():
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.MiddleButton,
            Qt.MouseButton.RightButton,
        ):
            self._panning = False
            self._update_cursor(event.position())
            event.accept()
            return

        if self._dragging_split and event.button() == Qt.MouseButton.LeftButton:
            self._dragging_split = False
            self._update_cursor(event.position())
            event.accept()
            return

        if self._erasing and event.button() == Qt.MouseButton.LeftButton:
            self._erasing = False
            pts = tuple(self._active_stroke_points)
            self._active_stroke_points.clear()
            if pts:
                stroke = EraserStroke(points=pts, radius=self._brush_radius_norm)
                self.stroke_completed.emit(stroke)
            self.update()
            event.accept()
            return

        if self._crop_drag_mode is not None and event.button() == Qt.MouseButton.LeftButton:
            self._crop_drag_mode = None
            self.crop_changed.emit(self._crop_rect)
            self.update()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: object) -> None:
        self._cursor_pos = None
        if self._tool_mode == ToolMode.ERASER:
            self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._tool_mode == ToolMode.CROP and self.has_image():
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.crop_confirmed.emit(self._crop_rect)
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape:
                self.crop_cancelled.emit()
                event.accept()
                return
        super().keyPressEvent(event)

    def _update_crop_drag(self, pos: QPointF) -> None:
        nx, ny = self._widget_to_norm(pos)
        mode = self._crop_drag_mode
        s = self._crop_drag_start_rect
        min_s = self.MIN_CROP_NORM

        if mode == "move":
            dx = nx - self._crop_drag_start_norm.x()
            dy = ny - self._crop_drag_start_norm.y()
            new_x = max(0.0, min(1.0 - s.width, s.x + dx))
            new_y = max(0.0, min(1.0 - s.height, s.y + dy))
            self._crop_rect = CropRect(new_x, new_y, s.width, s.height)
            self.crop_changed.emit(self._crop_rect)
            self.update()
            return

        if mode == "new":
            ax = self._crop_drag_start_norm.x()
            ay = self._crop_drag_start_norm.y()
            left = min(ax, nx)
            top = min(ay, ny)
            width = max(min_s, abs(nx - ax))
            height = max(min_s, abs(ny - ay))
            candidate = CropRect(left, top, width, height).clamped(min_size=min_s)
            self._crop_rect = self._apply_aspect_on_corner(
                candidate, anchor_left=(nx >= ax), anchor_top=(ny >= ay)
            )
            self.crop_changed.emit(self._crop_rect)
            self.update()
            return

        left, top, right, bottom = s.x, s.y, s.x + s.width, s.y + s.height
        if "w" in mode:
            left = max(0.0, min(right - min_s, nx))
        if "e" in mode:
            right = min(1.0, max(left + min_s, nx))
        if "n" in mode:
            top = max(0.0, min(bottom - min_s, ny))
        if "s" in mode:
            bottom = min(1.0, max(top + min_s, ny))

        candidate = CropRect(left, top, right - left, bottom - top).clamped(min_size=min_s)
        ratio = self._crop_aspect.ratio
        if ratio is not None and self._original_pixmap is not None:
            img_w = float(self._original_pixmap.width())
            img_h = float(self._original_pixmap.height())
            norm_ratio = ratio * (img_h / img_w) if img_w > 0 else ratio
            anchor_left = "w" not in mode
            anchor_top = "n" not in mode
            candidate = self._constrain_rect_edges(
                candidate,
                norm_ratio=norm_ratio,
                anchor_left=anchor_left,
                anchor_top=anchor_top,
                drive_by_height=(mode in ("n", "s")),
            )

        self._crop_rect = candidate
        self.crop_changed.emit(self._crop_rect)
        self.update()

    def _apply_aspect_on_corner(
        self,
        rect: CropRect,
        *,
        anchor_left: bool,
        anchor_top: bool,
    ) -> CropRect:
        ratio = self._crop_aspect.ratio
        if ratio is None or self._original_pixmap is None:
            return rect
        img_w = float(self._original_pixmap.width())
        img_h = float(self._original_pixmap.height())
        norm_ratio = ratio * (img_h / img_w) if img_w > 0 else ratio
        return self._constrain_rect_edges(
            rect,
            norm_ratio=norm_ratio,
            anchor_left=anchor_left,
            anchor_top=anchor_top,
            drive_by_height=False,
        )

    def _constrain_rect_edges(
        self,
        rect: CropRect,
        *,
        norm_ratio: float,
        anchor_left: bool,
        anchor_top: bool,
        drive_by_height: bool,
    ) -> CropRect:
        left, top, right, bottom = rect.x, rect.y, rect.x + rect.width, rect.y + rect.height
        if drive_by_height:
            h = rect.height
            w = h * norm_ratio
        else:
            w = rect.width
            h = w / norm_ratio

        max_w = (1.0 - left) if anchor_left else right
        max_h = (1.0 - top) if anchor_top else bottom

        if w > max_w:
            w = max_w
            h = w / norm_ratio
        if h > max_h:
            h = max_h
            w = h * norm_ratio

        w = max(self.MIN_CROP_NORM, w)
        h = max(self.MIN_CROP_NORM, h)
        new_x = left if anchor_left else max(0.0, right - w)
        new_y = top if anchor_top else max(0.0, bottom - h)
        return CropRect(new_x, new_y, w, h).clamped(min_size=self.MIN_CROP_NORM)

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        painter.fillRect(self.rect(), QColor(self._palette["backdrop"]))

        if not self.has_image():
            self._paint_empty_state(painter)
            return

        target_rect = self._image_display_rect()

        # Subtle drop shadow around the page sheet
        shadow_rect = target_rect.translated(3.0, 3.0)
        painter.fillRect(shadow_rect, QColor(self._palette["page_shadow"]))
        painter.fillRect(target_rect, Qt.GlobalColor.white)

        self._paint_image_layers(painter, target_rect)
        self._paint_active_eraser_stroke(painter, target_rect)

        if self._view_mode == ViewMode.SPLIT:
            self._paint_split_divider(painter, target_rect)

        if self._tool_mode == ToolMode.CROP:
            self._paint_crop_overlay(painter, target_rect)
        elif self._tool_mode == ToolMode.ERASER and self._cursor_pos is not None:
            self._paint_eraser_cursor(painter)

        if self._drag_active_drop:
            pen = QPen(QColor(self._palette["drop_border_active"]), 3, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(self.rect().adjusted(6, 6, -6, -6))

    def _paint_empty_state(self, painter: QPainter) -> None:
        margin = 36
        box = self.rect().adjusted(margin, margin, -margin, -margin)
        border_color = (
            self._palette["drop_border_active"]
            if self._drag_active_drop
            else self._palette["drop_border"]
        )
        painter.setBrush(QColor(self._palette["drop_bg"]))
        painter.setPen(QPen(QColor(border_color), 2, Qt.PenStyle.DashLine))
        painter.drawRoundedRect(box, 12, 12)

        painter.setPen(QColor(self._palette["text"]))
        title_font = painter.font()
        title_font.setPointSize(14)
        title_font.setBold(True)
        painter.setFont(title_font)
        title_rect = QRectF(box.left(), box.center().y() - 56, box.width(), 32)
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignCenter, "Bild hierher ziehen")

        painter.setPen(QColor(self._palette["muted_text"]))
        sub_font = painter.font()
        sub_font.setPointSize(10)
        sub_font.setBold(False)
        painter.setFont(sub_font)
        sub_rect = QRectF(box.left(), box.center().y() - 22, box.width(), 28)
        painter.drawText(
            sub_rect,
            Qt.AlignmentFlag.AlignCenter,
            "Unterstützte Formate: PNG, JPG, BMP, WEBP, TIFF",
        )

    def _paint_image_layers(self, painter: QPainter, target_rect: QRectF) -> None:
        orig = self._original_pixmap
        tmpl = self._template_pixmap or orig
        if orig is None or tmpl is None:
            return

        if self._view_mode == ViewMode.ORIGINAL or self._tool_mode == ToolMode.CROP:
            painter.drawPixmap(target_rect.toRect(), orig)
            return

        if self._view_mode == ViewMode.TEMPLATE:
            painter.drawPixmap(target_rect.toRect(), tmpl)
            return

        if self._view_mode == ViewMode.OVERLAY:
            painter.save()
            painter.setOpacity(self._overlay_opacity)
            painter.drawPixmap(target_rect.toRect(), orig)
            painter.setOpacity(1.0)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            painter.drawPixmap(target_rect.toRect(), tmpl)
            painter.restore()
            return

        if self._view_mode == ViewMode.SPLIT:
            split_x = self._split_line_x()
            left_clip = QRectF(
                target_rect.left(),
                target_rect.top(),
                split_x - target_rect.left(),
                target_rect.height(),
            )
            right_clip = QRectF(
                split_x,
                target_rect.top(),
                target_rect.right() - split_x,
                target_rect.height(),
            )
            painter.save()
            painter.setClipRect(left_clip)
            painter.drawPixmap(target_rect.toRect(), orig)
            painter.restore()

            painter.save()
            painter.setClipRect(right_clip)
            painter.drawPixmap(target_rect.toRect(), tmpl)
            painter.restore()

    def _paint_active_eraser_stroke(self, painter: QPainter, target_rect: QRectF) -> None:
        if not self._active_stroke_points or self._original_pixmap is None:
            return
        if self._view_mode == ViewMode.ORIGINAL or self._tool_mode == ToolMode.CROP:
            return

        min_dim = min(target_rect.width(), target_rect.height())
        diameter = max(2.0, self._brush_radius_norm * 2.0 * min_dim)
        pen = QPen(
            Qt.GlobalColor.white,
            diameter,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.save()
        painter.setClipRect(target_rect)
        painter.setPen(pen)
        pts = [
            QPointF(
                target_rect.left() + nx * target_rect.width(),
                target_rect.top() + ny * target_rect.height(),
            )
            for nx, ny in self._active_stroke_points
        ]
        if len(pts) == 1:
            painter.setBrush(Qt.GlobalColor.white)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(pts[0], diameter / 2.0, diameter / 2.0)
        else:
            path = QPainterPath(pts[0])
            for pt in pts[1:]:
                path.lineTo(pt)
            painter.drawPath(path)
        painter.restore()

    def _paint_split_divider(self, painter: QPainter, target_rect: QRectF) -> None:
        sx = self._split_line_x()
        accent = QColor(self._palette["split_handle"])
        painter.save()
        painter.setPen(QPen(accent, 2))
        painter.drawLine(QPointF(sx, target_rect.top()), QPointF(sx, target_rect.bottom()))
        cy = target_rect.center().y()
        painter.setBrush(accent)
        painter.setPen(QPen(Qt.GlobalColor.white, 2))
        painter.drawEllipse(QPointF(sx, cy), 9, 9)
        painter.restore()

    def _paint_crop_overlay(self, painter: QPainter, target_rect: QRectF) -> None:
        crop_px = self._crop_widget_rect()
        outer_path = QPainterPath()
        outer_path.addRect(target_rect)
        inner_path = QPainterPath()
        inner_path.addRect(crop_px)
        mask_path = outer_path.subtracted(inner_path)

        painter.save()
        painter.fillPath(mask_path, QColor(0, 0, 0, 145))

        # Rule-of-thirds guides
        painter.setPen(QPen(QColor(255, 255, 255, 130), 1, Qt.PenStyle.DashLine))
        for i in (1, 2):
            gx = crop_px.left() + crop_px.width() * (i / 3.0)
            gy = crop_px.top() + crop_px.height() * (i / 3.0)
            painter.drawLine(QPointF(gx, crop_px.top()), QPointF(gx, crop_px.bottom()))
            painter.drawLine(QPointF(crop_px.left(), gy), QPointF(crop_px.right(), gy))

        # Crop border
        accent = QColor(self._palette["accent"])
        painter.setPen(QPen(accent, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(crop_px)

        # Corner and edge handles
        painter.setBrush(Qt.GlobalColor.white)
        painter.setPen(QPen(accent, 2))
        r = self.HANDLE_RADIUS_PX
        for pt in self._crop_handle_positions(crop_px).values():
            painter.drawRect(QRectF(pt.x() - r / 2.0, pt.y() - r / 2.0, r, r))
        painter.restore()

    def _paint_eraser_cursor(self, painter: QPainter) -> None:
        if self._cursor_pos is None:
            return
        rect = self._image_display_rect()
        if not rect.contains(self._cursor_pos):
            return
        min_dim = min(rect.width(), rect.height())
        radius_px = max(2.0, self._brush_radius_norm * min_dim)
        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 210), 2.0))
        painter.drawEllipse(self._cursor_pos, radius_px, radius_px)
        painter.setPen(QPen(QColor(255, 255, 255, 230), 1.0, Qt.PenStyle.DashLine))
        painter.drawEllipse(self._cursor_pos, max(1.0, radius_px - 1.0), max(1.0, radius_px - 1.0))
        painter.restore()
