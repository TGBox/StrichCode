"""Pure image transformation and contour template generation pipeline."""

import itertools
from collections.abc import Sequence

import cv2
import numpy as np

from src.core.image_io import cap_image_size
from src.core.models import (
    CropRect,
    EraserStroke,
    ProcessingMethod,
    TemplateParams,
    TransformState,
)


def _canonicalize_orientation(state: TransformState) -> tuple[int, bool]:
    """Convert arbitrary TransformState orientation into canonical (rot_steps_cw, flip_h)."""
    steps = (state.normalized_rotation() // 90) % 4
    flip_h = state.flip_horizontal
    if state.flip_vertical:
        # flip_v(flip_h^f(rot^r)) == flip_h^(f^1)(rot^(r+2))
        steps = (steps + 2) % 4
        flip_h = not flip_h
    return steps, flip_h


def rotate_transform_cw(state: TransformState, steps_cw: int = 1) -> TransformState:
    """Return a new TransformState rotated clockwise by 90 * steps_cw degrees."""
    steps = steps_cw % 4
    if steps == 0:
        return state

    cur_steps, flip_h = _canonicalize_orientation(state)
    new_steps = (cur_steps - steps if flip_h else cur_steps + steps) % 4
    new_crop = transform_crop_rect_rotate_cw(state.crop_rect, steps)
    return TransformState(
        rotation_deg=new_steps * 90,
        flip_horizontal=flip_h,
        flip_vertical=False,
        crop_rect=new_crop,
    )


def flip_transform(
    state: TransformState,
    *,
    horizontal: bool = False,
    vertical: bool = False,
) -> TransformState:
    """Return a new TransformState flipped horizontally and/or vertically in view space."""
    cur_steps, flip_h = _canonicalize_orientation(state)
    new_crop = state.crop_rect

    if horizontal:
        flip_h = not flip_h
        new_crop = transform_crop_rect_flip(new_crop, horizontal=True)

    if vertical:
        cur_steps = (cur_steps + 2) % 4
        flip_h = not flip_h
        new_crop = transform_crop_rect_flip(new_crop, vertical=True)

    return TransformState(
        rotation_deg=cur_steps * 90,
        flip_horizontal=flip_h,
        flip_vertical=False,
        crop_rect=new_crop,
    )


def apply_transform(
    image_rgb: np.ndarray,
    transform: TransformState,
    max_dimension: int = 2400,
) -> np.ndarray:
    """Apply rotation, flips, normalized crop, and size cap to an RGB image."""
    result = image_rgb

    rot = transform.normalized_rotation()
    if rot == 90:
        result = cv2.rotate(result, cv2.ROTATE_90_CLOCKWISE)
    elif rot == 180:
        result = cv2.rotate(result, cv2.ROTATE_180)
    elif rot == 270:
        result = cv2.rotate(result, cv2.ROTATE_90_COUNTERCLOCKWISE)

    if transform.flip_horizontal:
        result = cv2.flip(result, 1)
    if transform.flip_vertical:
        result = cv2.flip(result, 0)

    if transform.crop_rect is not None and not transform.crop_rect.is_full():
        crop = transform.crop_rect.clamped()
        height, width = result.shape[:2]
        x0 = max(0, min(width - 1, round(crop.x * width)))
        y0 = max(0, min(height - 1, round(crop.y * height)))
        x1 = max(x0 + 1, min(width, round((crop.x + crop.width) * width)))
        y1 = max(y0 + 1, min(height, round((crop.y + crop.height) * height)))
        result = result[y0:y1, x0:x1]

    result = cap_image_size(result, max_dimension=max_dimension)
    return np.ascontiguousarray(result)


def _rotate_point_cw(x: float, y: float, steps_cw: int) -> tuple[float, float]:
    steps = steps_cw % 4
    if steps == 1:
        return (1.0 - y, x)
    if steps == 2:
        return (1.0 - x, 1.0 - y)
    if steps == 3:
        return (y, 1.0 - x)
    return (x, y)


def transform_crop_rect_rotate_cw(crop: CropRect | None, steps_cw: int) -> CropRect | None:
    """Rotate a normalized CropRect clockwise by 90 * steps_cw degrees."""
    if crop is None:
        return None
    steps = steps_cw % 4
    if steps == 0:
        return crop
    c = crop.clamped()
    corners = (
        _rotate_point_cw(c.x, c.y, steps),
        _rotate_point_cw(c.x + c.width, c.y + c.height, steps),
    )
    xs = [pt[0] for pt in corners]
    ys = [pt[1] for pt in corners]
    return CropRect(
        x=min(xs),
        y=min(ys),
        width=max(xs) - min(xs),
        height=max(ys) - min(ys),
    ).clamped()


def transform_crop_rect_flip(
    crop: CropRect | None,
    *,
    horizontal: bool = False,
    vertical: bool = False,
) -> CropRect | None:
    """Flip a normalized CropRect horizontally and/or vertically."""
    if crop is None:
        return None
    c = crop.clamped()
    x = 1.0 - (c.x + c.width) if horizontal else c.x
    y = 1.0 - (c.y + c.height) if vertical else c.y
    return CropRect(x=x, y=y, width=c.width, height=c.height).clamped()


def transform_strokes_rotate_cw(
    strokes: Sequence[EraserStroke],
    steps_cw: int,
) -> list[EraserStroke]:
    """Rotate normalized eraser strokes clockwise by 90 * steps_cw degrees."""
    steps = steps_cw % 4
    if steps == 0:
        return list(strokes)
    return [
        EraserStroke(
            points=tuple(_rotate_point_cw(px, py, steps) for px, py in stroke.points),
            radius=stroke.radius,
        )
        for stroke in strokes
    ]


def transform_strokes_flip(
    strokes: Sequence[EraserStroke],
    *,
    horizontal: bool = False,
    vertical: bool = False,
) -> list[EraserStroke]:
    """Flip normalized eraser strokes horizontally and/or vertically."""
    if not horizontal and not vertical:
        return list(strokes)
    return [
        EraserStroke(
            points=tuple(
                (
                    1.0 - px if horizontal else px,
                    1.0 - py if vertical else py,
                )
                for px, py in stroke.points
            ),
            radius=stroke.radius,
        )
        for stroke in strokes
    ]


def transform_strokes_crop(
    strokes: Sequence[EraserStroke],
    crop: CropRect,
) -> list[EraserStroke]:
    """Remap normalized eraser strokes into a cropped sub-rectangle."""
    c = crop.clamped()
    radius_scale = 1.0 / max(min(c.width, c.height), 1e-4)
    remapped: list[EraserStroke] = []
    for stroke in strokes:
        if not stroke.points:
            continue
        new_radius = stroke.radius * radius_scale
        pts = tuple(((px - c.x) / c.width, (py - c.y) / c.height) for px, py in stroke.points)
        # Keep strokes whose bounding box + radius intersects [0, 1]^2
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        margin = new_radius
        if max(xs) + margin < 0.0 or min(xs) - margin > 1.0:
            continue
        if max(ys) + margin < 0.0 or min(ys) - margin > 1.0:
            continue
        remapped.append(EraserStroke(points=pts, radius=new_radius))
    return remapped


def _simplify_image(image_rgb: np.ndarray, simplification: int, scale: float) -> np.ndarray:
    """Smooth flat textures while preserving major edges."""
    s = max(0, min(100, simplification))
    if s == 0:
        return image_rgb

    work = image_rgb
    passes = 1 + (s // 30)
    d = 5 if s < 35 else (7 if s < 70 else 9)
    sigma_color = 20.0 + s * 0.9
    sigma_space = (5.0 + s * 0.15) * min(scale, 1.5)

    for _ in range(passes):
        work = cv2.bilateralFilter(work, d=d, sigmaColor=sigma_color, sigmaSpace=sigma_space)

    if s >= 60:
        ksize = 5 if (s >= 85 and scale >= 1.2) else 3
        work = cv2.medianBlur(work, ksize)

    return work


def _extract_binary_lines(
    simplified_rgb: np.ndarray,
    params: TemplateParams,
    scale: float,
) -> np.ndarray:
    """Extract a binary mask where 255 represents line pixels and 0 represents background."""
    gray = cv2.cvtColor(simplified_rgb, cv2.COLOR_RGB2GRAY)
    detail = max(0, min(100, params.detail))
    simplification = max(0, min(100, params.simplification))

    if params.method == ProcessingMethod.LINE_ART:
        sigma = max(2.0, (4.0 + simplification * 0.08) * scale)
        blurred = cv2.GaussianBlur(gray, (0, 0), sigmaX=sigma)
        divided = cv2.divide(gray, blurred, scale=255.0)
        thresh = 205.0 + (detail / 100.0) * 44.0
        return np.where(divided < thresh, 255, 0).astype(np.uint8)

    if params.method == ProcessingMethod.ADAPTIVE:
        block_size = max(3, round(11.0 * scale) | 1)
        c_val = 14.0 - (detail / 100.0) * 12.0
        return cv2.adaptiveThreshold(
            gray,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV,
            block_size,
            c_val,
        )

    if params.method == ProcessingMethod.CANNY:
        gray_blur = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(0.8, 0.8 * scale))
        high = max(25.0, 220.0 - detail * 1.9)
        low = high * 0.4
        return cv2.Canny(gray_blur, low, high)

    raise ValueError(f"Unsupported processing method: {params.method}")


def _remove_speckles(binary_dark: np.ndarray, noise_reduction: int, scale: float) -> np.ndarray:
    """Remove small isolated connected components below an area threshold."""
    nr = max(0, min(100, noise_reduction))
    if nr == 0:
        return binary_dark

    min_area = round((nr**1.6) * 0.15 * (scale**2))
    if min_area <= 1:
        return binary_dark

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(binary_dark, connectivity=8)
    if num_labels <= 1:
        return binary_dark

    keep = stats[:, cv2.CC_STAT_AREA] >= min_area
    keep[0] = False  # Background component is always 0
    return np.where(keep[labels], 255, 0).astype(np.uint8)


def _apply_line_thickness(
    binary_dark: np.ndarray,
    params: TemplateParams,
    scale: float,
) -> np.ndarray:
    """Dilate extracted binary lines according to requested line thickness."""
    thickness = max(1, min(5, params.line_thickness))
    radius = 0
    if thickness > 1:
        radius = max(1, round((thickness - 1) * 0.85 * scale))
    elif params.method == ProcessingMethod.CANNY and scale >= 1.4:
        radius = 1

    if radius <= 0:
        return binary_dark

    kernel_size = 2 * radius + 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
    return cv2.dilate(binary_dark, kernel, iterations=1)


def render_eraser_mask(shape_hw: tuple[int, int], strokes: Sequence[EraserStroke]) -> np.ndarray:
    """Rasterize normalized eraser strokes into a uint8 mask (255 = erased)."""
    height, width = shape_hw
    mask = np.zeros((height, width), dtype=np.uint8)
    if not strokes:
        return mask

    min_dim = float(min(height, width))
    for stroke in strokes:
        if not stroke.points:
            continue
        diameter = max(1, round(stroke.radius * 2.0 * min_dim))
        radius_px = max(1, diameter // 2)
        pixel_pts = [
            (round(px * (width - 1)), round(py * (height - 1))) for px, py in stroke.points
        ]
        if len(pixel_pts) == 1:
            cv2.circle(mask, pixel_pts[0], radius_px, 255, thickness=-1, lineType=cv2.LINE_AA)
        else:
            for p0, p1 in itertools.pairwise(pixel_pts):
                cv2.line(mask, p0, p1, 255, thickness=diameter, lineType=cv2.LINE_AA)
    return mask


def apply_eraser_strokes(
    template_gray: np.ndarray,
    strokes: Sequence[EraserStroke],
) -> np.ndarray:
    """Composite eraser strokes onto an existing grayscale template by whitening erased pixels."""
    if not strokes:
        return template_gray

    eraser_mask = render_eraser_mask(template_gray.shape[:2], strokes)
    if not np.any(eraser_mask):
        return template_gray

    # Blend smoothly to white (255) using anti-aliased eraser alpha
    erase_alpha = eraser_mask.astype(np.float32) / 255.0
    blended = template_gray.astype(np.float32) * (1.0 - erase_alpha) + 255.0 * erase_alpha
    return np.clip(np.rint(blended), 0, 255).astype(np.uint8)


def generate_template(
    image_rgb: np.ndarray,
    params: TemplateParams,
    strokes: Sequence[EraserStroke] = (),
) -> np.ndarray:
    """Generate a grayscale tracing template (uint8, 255 = white background) from an RGB image."""
    if image_rgb.ndim != 3 or image_rgb.shape[2] != 3:
        raise ValueError(f"Expected (H, W, 3) RGB image, got shape {image_rgb.shape}")

    height, width = image_rgb.shape[:2]
    scale = max(max(height, width) / 1000.0, 0.5)

    simplified = _simplify_image(image_rgb, params.simplification, scale)
    binary_dark = _extract_binary_lines(simplified, params, scale)
    binary_dark = _remove_speckles(binary_dark, params.noise_reduction, scale)
    binary_dark = _apply_line_thickness(binary_dark, params, scale)

    alpha = cv2.GaussianBlur(binary_dark.astype(np.float32) / 255.0, (3, 3), 0.6)
    if strokes:
        eraser_mask = render_eraser_mask((height, width), strokes)
        alpha = alpha * (1.0 - eraser_mask.astype(np.float32) / 255.0)

    strength = max(0.1, min(1.0, params.line_darkness / 100.0))
    output = np.clip(np.rint(255.0 * (1.0 - alpha * strength)), 0, 255).astype(np.uint8)
    return np.ascontiguousarray(output)
