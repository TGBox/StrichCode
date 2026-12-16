"""Background Qt worker for non-blocking contour template generation."""

import threading

import numpy as np
from PySide6.QtCore import QObject, Signal, Slot

from src.core.models import TemplateParams
from src.core.pipeline import generate_template


class ProcessingWorker(QObject):
    """Runs template generation off the UI thread with stale-request skipping."""

    result_ready = Signal(int, object)
    error_occurred = Signal(int, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._latest_request_id = 0

    def set_latest_request_id(self, request_id: int) -> None:
        """Record the newest dispatched request ID from the UI thread."""
        with self._lock:
            self._latest_request_id = request_id

    def _is_stale(self, request_id: int) -> bool:
        with self._lock:
            return request_id < self._latest_request_id

    @Slot(int, object, object)
    def process(self, request_id: int, working_rgb: object, params: object) -> None:
        """Compute the base grayscale template if the request is still current."""
        if self._is_stale(request_id):
            return

        if not isinstance(working_rgb, np.ndarray) or not isinstance(params, TemplateParams):
            self.error_occurred.emit(request_id, "Ungültige Eingabedaten für die Verarbeitung.")
            return

        try:
            template_gray = generate_template(working_rgb, params, strokes=())
        except Exception as exc:  # noqa: BLE001
            if not self._is_stale(request_id):
                self.error_occurred.emit(request_id, str(exc))
            return

        if self._is_stale(request_id):
            return

        self.result_ready.emit(request_id, template_gray)
