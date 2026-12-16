"""Predefined template presets with German user-facing names."""

from src.core.models import Preset, ProcessingMethod, TemplateParams

PRESETS: tuple[Preset, ...] = (
    Preset(
        id="standard",
        name="Standard (Ausgewogen)",
        description="Ausgewogene Konturen für Alltagsfotos und klare Motive.",
        params=TemplateParams(
            method=ProcessingMethod.LINE_ART,
            simplification=45,
            detail=50,
            noise_reduction=35,
            line_thickness=2,
            line_darkness=85,
        ),
    ),
    Preset(
        id="simplified",
        name="Stark vereinfacht",
        description="Glättet feine Texturen und Hintergründe stark für ruhige Vorlagen.",
        params=TemplateParams(
            method=ProcessingMethod.LINE_ART,
            simplification=75,
            detail=35,
            noise_reduction=65,
            line_thickness=3,
            line_darkness=85,
        ),
    ),
    Preset(
        id="detailed",
        name="Feine Details",
        description="Erhält mehr feine Binnenlinien und Details des Ausgangsbildes.",
        params=TemplateParams(
            method=ProcessingMethod.LINE_ART,
            simplification=20,
            detail=70,
            noise_reduction=20,
            line_thickness=1,
            line_darkness=85,
        ),
    ),
    Preset(
        id="bold_outlines",
        name="Klare Umrisse (Kräftig)",
        description="Kontrastreiche, geschlossene Konturen mit adaptivem Schwellwert.",
        params=TemplateParams(
            method=ProcessingMethod.ADAPTIVE,
            simplification=65,
            detail=50,
            noise_reduction=55,
            line_thickness=2,
            line_darkness=90,
        ),
    ),
    Preset(
        id="architecture",
        name="Architektur & Geometrie",
        description="Präzise Kanten für Gebäude, Fahrzeuge und technische Motive.",
        params=TemplateParams(
            method=ProcessingMethod.CANNY,
            simplification=40,
            detail=50,
            noise_reduction=30,
            line_thickness=2,
            line_darkness=85,
        ),
    ),
    Preset(
        id="light_tracing",
        name="Dezent zum Abpausen (Hellgrau)",
        description="Helle graue Linien, ideal zum direkten Überzeichnen auf Papier.",
        params=TemplateParams(
            method=ProcessingMethod.LINE_ART,
            simplification=55,
            detail=45,
            noise_reduction=45,
            line_thickness=2,
            line_darkness=35,
        ),
    ),
)


def get_preset_by_id(preset_id: str) -> Preset | None:
    """Return the preset matching preset_id, or None if not found."""
    for preset in PRESETS:
        if preset.id == preset_id:
            return preset
    return None
