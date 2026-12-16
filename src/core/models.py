"""Domain data models for StrichCode template generation."""

from dataclasses import dataclass
from enum import StrEnum


class ProcessingMethod(StrEnum):
    """Contour extraction algorithm options."""

    LINE_ART = "line_art"
    ADAPTIVE = "adaptive"
    CANNY = "canny"

    @property
    def label(self) -> str:
        """Return the German display label for the UI."""
        labels = {
            ProcessingMethod.LINE_ART: "Saubere Konturen",
            ProcessingMethod.ADAPTIVE: "Klare Umrisse",
            ProcessingMethod.CANNY: "Feine Kanten",
        }
        return labels[self]


class PageOrientation(StrEnum):
    """Page orientation options for PDF export and printing."""

    AUTO = "auto"
    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"

    @property
    def label(self) -> str:
        """Return the German display label for the UI."""
        labels = {
            PageOrientation.AUTO: "Automatisch",
            PageOrientation.PORTRAIT: "Hochformat",
            PageOrientation.LANDSCAPE: "Querformat",
        }
        return labels[self]


@dataclass(frozen=True, slots=True)
class CropRect:
    """Normalized crop rectangle in [0.0, 1.0] coordinates."""

    x: float
    y: float
    width: float
    height: float

    def clamped(self, min_size: float = 0.01) -> "CropRect":
        """Return a valid rectangle clamped within [0.0, 1.0] bounds."""
        min_dim = max(1e-4, min(min_size, 1.0))
        x = max(0.0, min(self.x, 1.0 - min_dim))
        y = max(0.0, min(self.y, 1.0 - min_dim))
        width = max(min_dim, min(self.width, 1.0 - x))
        height = max(min_dim, min(self.height, 1.0 - y))
        return CropRect(x=x, y=y, width=width, height=height)

    def is_full(self, tolerance: float = 1e-4) -> bool:
        """Return True if the crop rectangle covers the entire image."""
        c = self.clamped()
        return (
            c.x <= tolerance
            and c.y <= tolerance
            and c.width >= 1.0 - tolerance
            and c.height >= 1.0 - tolerance
        )

    def compose_subrect(self, sub: "CropRect") -> "CropRect":
        """Map a normalized sub-rectangle inside this crop back into outer coordinates."""
        outer = self.clamped()
        inner = sub.clamped()
        return CropRect(
            x=outer.x + inner.x * outer.width,
            y=outer.y + inner.y * outer.height,
            width=inner.width * outer.width,
            height=inner.height * outer.height,
        ).clamped()


@dataclass(frozen=True, slots=True)
class TransformState:
    """Geometric transformations applied to the source image prior to contour extraction."""

    rotation_deg: int = 0
    flip_horizontal: bool = False
    flip_vertical: bool = False
    crop_rect: CropRect | None = None

    def normalized_rotation(self) -> int:
        """Return rotation normalized to {0, 90, 180, 270}."""
        return (round(self.rotation_deg / 90) * 90) % 360


@dataclass(frozen=True, slots=True)
class TemplateParams:
    """Parameters controlling contour extraction and line rendering."""

    method: ProcessingMethod = ProcessingMethod.LINE_ART
    simplification: int = 45
    detail: int = 50
    noise_reduction: int = 35
    line_thickness: int = 2
    line_darkness: int = 85


@dataclass(frozen=True, slots=True)
class EraserStroke:
    """Single eraser brush stroke in normalized [0.0, 1.0] working-image coordinates."""

    points: tuple[tuple[float, float], ...]
    radius: float


@dataclass(frozen=True, slots=True)
class Preset:
    """Named template preset bundling a parameter configuration."""

    id: str
    name: str
    description: str
    params: TemplateParams
