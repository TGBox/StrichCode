"""Application entry point for StrichCode."""

import sys

from PySide6.QtWidgets import QApplication

from src.ui.main_window import MainWindow


def main() -> None:
    """Launch the StrichCode desktop application."""
    app = QApplication(sys.argv)
    app.setApplicationName("StrichCode")
    app.setOrganizationName("StrichCode")

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
