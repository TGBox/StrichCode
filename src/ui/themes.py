"""Light and Dark theme stylesheets and canvas color palettes."""

from enum import StrEnum


class ThemeMode(StrEnum):
    """Supported application UI themes."""

    DARK = "dark"
    LIGHT = "light"


def get_canvas_palette(theme: ThemeMode) -> dict[str, str]:
    """Return theme-specific colors used by TemplateCanvas custom painting."""
    if theme == ThemeMode.DARK:
        return {
            "backdrop": "#1b1d21",
            "drop_bg": "#23262c",
            "drop_border": "#4a5260",
            "drop_border_active": "#4c9aff",
            "text": "#eef1f6",
            "muted_text": "#a7b0be",
            "accent": "#4c9aff",
            "split_handle": "#4c9aff",
            "page_shadow": "#0e1013",
        }
    return {
        "backdrop": "#d8dde5",
        "drop_bg": "#eef1f6",
        "drop_border": "#9aa4b2",
        "drop_border_active": "#1f6feb",
        "text": "#1b2028",
        "muted_text": "#4d5766",
        "accent": "#1f6feb",
        "split_handle": "#1f6feb",
        "page_shadow": "#a5aebc",
    }


def get_stylesheet(theme: ThemeMode) -> str:
    """Return the Qt QSS stylesheet for the selected theme."""
    if theme == ThemeMode.DARK:
        c = {
            "bg": "#202227",
            "surface": "#282b31",
            "surface_alt": "#31353d",
            "border": "#3f4550",
            "text": "#f1f3f6",
            "muted": "#adb5c2",
            "accent": "#3b82f6",
            "accent_hover": "#4f8ff7",
            "accent_pressed": "#2563eb",
            "checked_bg": "#1d4ed8",
            "checked_border": "#93c5fd",
            "hover_bg": "#373c46",
            "disabled_text": "#6d7482",
            "slider_groove": "#3f4550",
        }
    else:
        c = {
            "bg": "#f3f5f8",
            "surface": "#ffffff",
            "surface_alt": "#e7ebf1",
            "border": "#c5cdd8",
            "text": "#171b21",
            "muted": "#4b5563",
            "accent": "#1d4ed8",
            "accent_hover": "#2563eb",
            "accent_pressed": "#1e40af",
            "checked_bg": "#dbeafe",
            "checked_border": "#1d4ed8",
            "hover_bg": "#e2e8f0",
            "disabled_text": "#9aa3af",
            "slider_groove": "#cbd5e1",
        }

    checked_text = "#ffffff" if theme == ThemeMode.DARK else "#1e3a8a"

    return f"""
    QMainWindow, QWidget {{
        background-color: {c["bg"]};
        color: {c["text"]};
        font-size: 13px;
    }}

    QMenuBar {{
        background-color: {c["surface"]};
        color: {c["text"]};
        border-bottom: 1px solid {c["border"]};
        padding: 2px 4px;
    }}
    QMenuBar::item {{
        background: transparent;
        padding: 4px 10px;
        border-radius: 4px;
    }}
    QMenuBar::item:selected {{
        background-color: {c["hover_bg"]};
    }}

    QMenu {{
        background-color: {c["surface"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 24px 6px 12px;
        border-radius: 4px;
    }}
    QMenu::item:selected {{
        background-color: {c["accent"]};
        color: #ffffff;
    }}
    QMenu::item:disabled {{
        color: {c["disabled_text"]};
    }}
    QMenu::separator {{
        height: 1px;
        background: {c["border"]};
        margin: 4px 8px;
    }}

    QToolBar {{
        background-color: {c["surface"]};
        border-bottom: 1px solid {c["border"]};
        spacing: 4px;
        padding: 4px 8px;
    }}
    QToolBar::separator {{
        width: 1px;
        background: {c["border"]};
        margin: 4px 6px;
    }}

    QToolButton {{
        background-color: transparent;
        color: {c["text"]};
        border: 1px solid transparent;
        border-radius: 5px;
        padding: 5px 9px;
        font-weight: 500;
    }}
    QToolButton:hover {{
        background-color: {c["hover_bg"]};
        border-color: {c["border"]};
    }}
    QToolButton:checked {{
        background-color: {c["checked_bg"]};
        border: 1px solid {c["checked_border"]};
        color: {checked_text};
        font-weight: 600;
    }}
    QToolButton:disabled {{
        color: {c["disabled_text"]};
    }}

    QScrollArea {{
        border: none;
        background-color: {c["bg"]};
    }}

    QGroupBox {{
        background-color: {c["surface"]};
        border: 1px solid {c["border"]};
        border-radius: 8px;
        margin-top: 12px;
        padding: 12px 10px 10px 10px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 10px;
        padding: 0 6px;
        color: {c["text"]};
        background-color: {c["surface"]};
    }}

    QLabel {{
        background-color: transparent;
        color: {c["text"]};
    }}
    QLabel[muted="true"] {{
        color: {c["muted"]};
    }}

    QPushButton {{
        background-color: {c["surface_alt"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        border-radius: 6px;
        padding: 7px 12px;
        font-weight: 500;
    }}
    QPushButton:hover {{
        background-color: {c["hover_bg"]};
        border-color: {c["accent"]};
    }}
    QPushButton:pressed {{
        background-color: {c["border"]};
    }}
    QPushButton:disabled {{
        color: {c["disabled_text"]};
        background-color: {c["surface"]};
        border-color: {c["border"]};
    }}
    QPushButton[primary="true"] {{
        background-color: {c["accent"]};
        color: #ffffff;
        border: 1px solid {c["accent"]};
        font-weight: 600;
    }}
    QPushButton[primary="true"]:hover {{
        background-color: {c["accent_hover"]};
        border-color: {c["accent_hover"]};
    }}
    QPushButton[primary="true"]:pressed {{
        background-color: {c["accent_pressed"]};
    }}
    QPushButton[primary="true"]:disabled {{
        background-color: {c["surface_alt"]};
        color: {c["disabled_text"]};
        border-color: {c["border"]};
    }}

    QComboBox, QSpinBox {{
        background-color: {c["surface_alt"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        border-radius: 5px;
        padding: 5px 8px;
        min-height: 20px;
    }}
    QComboBox:hover, QSpinBox:hover {{
        border-color: {c["accent"]};
    }}
    QComboBox:disabled, QSpinBox:disabled {{
        color: {c["disabled_text"]};
    }}
    QComboBox QAbstractItemView {{
        background-color: {c["surface"]};
        color: {c["text"]};
        border: 1px solid {c["border"]};
        selection-background-color: {c["accent"]};
        selection-color: #ffffff;
    }}

    QSlider::groove:horizontal {{
        height: 6px;
        background: {c["slider_groove"]};
        border-radius: 3px;
    }}
    QSlider::sub-page:horizontal {{
        background: {c["accent"]};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: {c["text"]};
        border: 2px solid {c["accent"]};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 8px;
    }}
    QSlider::handle:horizontal:hover {{
        background: {c["accent"]};
    }}
    QSlider::handle:horizontal:disabled {{
        background: {c["disabled_text"]};
        border-color: {c["border"]};
    }}

    QStatusBar {{
        background-color: {c["surface"]};
        color: {c["text"]};
        border-top: 1px solid {c["border"]};
        padding: 2px 8px;
    }}

    QSplitter::handle {{
        background-color: {c["border"]};
        width: 2px;
    }}
    """
