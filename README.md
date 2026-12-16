# StrichCode

Offline-Desktop-App (PySide6) zum Generieren vereinfachter, proportionsgetreuer Abpausvorlagen aus Inputbildern.

## Funktionen

- **Bildimport:** PNG, JPG, BMP, WEBP, TIFF per Dateidialog oder Drag & Drop (inkl. EXIF-Ausrichtung und weißem Hintergrund bei Transparenz)
- **Geometrie & Zuschnitt:** Interaktiver Zuschnitt (Frei, A4 Hoch-/Querformat, 1:1), 90°-Drehung, horizontales/vertikales Spiegeln
- **Kontur-Pipeline (offline):** 3 Verfahren (*Saubere Konturen*, *Klare Umrisse*, *Feine Kanten*), 6 Presets und Live-Regler für Vereinfachung, Detailgrad, Störpunkt-Entfernung, Linienstärke und Linienhelligkeit (10–100 %)
- **Radierer:** Frei einstellbare Pinselgröße mit Rückgängig/Wiederholen (`Strg+Z` / `Strg+Y`)
- **Ansichtsmodi:** Vorlage, Original, Überlagerung (mit Deckkraft) und geteilter Vergleich, Zoom & Pan, Dark/Light-Theme, Vollbild (`F11`)
- **Export & Druck:** PNG, zentriertes A4-PDF (Hoch-/Querformat/Automatisch) und direkter Druck

## Voraussetzungen

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)

## Setup & Ausführung

```bash
uv sync

# GUI starten
uv run main
# oder:
uv run StrichCode

# Tests ausführen
uv run pytest

# Code formatieren & prüfen
uv run format
uv run lint

# Standalone-Exe mit PyInstaller bauen
uv run build
```

## Projektstruktur

```text
StrichCode/
├── src/
│   ├── __init__.py
│   ├── main.py
│   ├── build.py
│   ├── tools.py
│   ├── core/
│   │   ├── models.py
│   │   ├── presets.py
│   │   ├── image_io.py
│   │   ├── pipeline.py
│   │   ├── worker.py
│   │   └── exporter.py
│   └── ui/
│       ├── themes.py
│       ├── canvas.py
│       ├── control_panel.py
│       └── main_window.py
├── tests/
├── pyproject.toml
└── README.md
```
