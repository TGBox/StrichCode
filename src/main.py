"""Application entry point for StrichCode."""

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from src.ui.main_window import MainWindow


def get_asset_path(filename: str) -> Path:
    """Return the resolved path to a bundled asset file."""
    base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base_dir / "assets" / filename


def main() -> None:
    """Launch the StrichCode desktop application."""
    app = QApplication(sys.argv)
    app.setApplicationName("StrichCode")
    app.setOrganizationName("StrichCode")

    window = MainWindow()
    icon_path = get_asset_path("StrichCode.ico")
    if icon_path.is_file():
        icon = QIcon(str(icon_path))
        app.setWindowIcon(icon)
        window.setWindowIcon(icon)

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
