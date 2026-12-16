"""Tests for image transformation and contour extraction pipeline."""

import cv2
import numpy as np
import pytest

from src.core.models import (
    CropRect,
    EraserStroke,
    ProcessingMethod,
    TemplateParams,
    TransformState,
)
from src.core.pipeline import (
    apply_eraser_strokes,
    apply_transform,
    flip_transform,
    generate_template,
    rotate_transform_cw,
    transform_strokes_crop,
    transform_strokes_flip,
    transform_strokes_rotate_cw,
)


def _make_synthetic_image(width: int = 320, height: int = 240) -> np.ndarray:
    """Create a synthetic RGB image with bold geometric shapes and tiny speckles."""
    img = np.full((height, width, 3), 235, dtype=np.uint8)
    # Add light subtle texture
    rng = np.random.default_rng(42)
    noise = rng.integers(-6, 7, size=(height, width, 3), dtype=np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    # Dark circle and rectangle
    cv2.circle(img, (100, 120), 55, (30, 30, 30), thickness=-1)
    cv2.rectangle(img, (185, 55), (285, 185), (45, 70, 110), thickness=4)
    # Tiny isolated dot (noise speckle)
    cv2.rectangle(img, (25, 25), (27, 27), (0, 0, 0), thickness=-1)
    return img


@pytest.mark.parametrize("method", list(ProcessingMethod))
def test_generate_template_all_methods(method: ProcessingMethod) -> None:
    img = _make_synthetic_image()
    params = TemplateParams(method=method, simplification=40, detail=55, noise_reduction=25)
    out = generate_template(img, params)

    assert out.shape == (img.shape[0], img.shape[1])
    assert out.dtype == np.uint8
    # White background and clear dark lines
    assert np.mean(out == 255) > 0.5
    assert np.min(out) < 120


def test_line_darkness_controls_output_gray_level() -> None:
    img = _make_synthetic_image()
    dark_params = TemplateParams(line_darkness=100)
    light_params = TemplateParams(line_darkness=30)

    dark_out = generate_template(img, dark_params)
    light_out = generate_template(img, light_params)

    assert np.min(dark_out) < 25
    assert np.min(light_out) >= 155
    # Background remains pure white in both
    assert np.max(light_out) == 255


def test_noise_reduction_removes_small_speckles() -> None:
    img = np.full((240, 320, 3), 255, dtype=np.uint8)
    # Large shape
    cv2.circle(img, (180, 120), 50, (20, 20, 20), thickness=4)
    # Isolated 3x3 speckle in top-left corner
    img[20:23, 20:23] = 0

    no_nr = generate_template(
        img,
        TemplateParams(method=ProcessingMethod.ADAPTIVE, simplification=0, noise_reduction=0),
    )
    high_nr = generate_template(
        img,
        TemplateParams(method=ProcessingMethod.ADAPTIVE, simplification=0, noise_reduction=60),
    )

    # Speckle region is dark without noise reduction, pure white with noise reduction
    assert np.min(no_nr[15:28, 15:28]) < 180
    assert np.all(high_nr[15:28, 15:28] == 255)
    # Main circle remains visible
    assert np.min(high_nr[65:175, 125:235]) < 150


def test_line_thickness_increases_line_pixels() -> None:
    img = _make_synthetic_image()
    thin = generate_template(img, TemplateParams(line_thickness=1, line_darkness=100))
    thick = generate_template(img, TemplateParams(line_thickness=4, line_darkness=100))

    assert np.sum(thick < 250) > np.sum(thin < 250)


def test_apply_transform_rotate_flip_crop_and_cap() -> None:
    img = np.zeros((100, 200, 3), dtype=np.uint8)
    img[:, :100] = (255, 0, 0)  # Left half red
    img[:, 100:] = (0, 0, 255)  # Right half blue

    rot90 = apply_transform(img, TransformState(rotation_deg=90))
    assert rot90.shape == (200, 100, 3)

    flipped = apply_transform(img, TransformState(flip_horizontal=True))
    assert flipped.shape == (100, 200, 3)
    assert tuple(flipped[50, 10]) == (0, 0, 255)
    assert tuple(flipped[50, 190]) == (255, 0, 0)

    cropped = apply_transform(
        img,
        TransformState(crop_rect=CropRect(0.0, 0.0, 0.5, 0.5)),
    )
    assert cropped.shape == (50, 100, 3)
    assert np.all(cropped == np.array([255, 0, 0], dtype=np.uint8))

    oversized = np.zeros((300, 500, 3), dtype=np.uint8)
    capped = apply_transform(oversized, TransformState(), max_dimension=100)
    assert capped.shape == (60, 100, 3)


def test_dihedral_rotate_after_flip_consistency() -> None:
    img = np.arange(12, dtype=np.uint8).reshape(3, 4, 1)
    img_rgb = np.repeat(img, 3, axis=2)

    # Flip horizontally, then rotate CW in view space
    state = flip_transform(TransformState(), horizontal=True)
    state = rotate_transform_cw(state, 1)

    expected = cv2.rotate(cv2.flip(img_rgb, 1), cv2.ROTATE_90_CLOCKWISE)
    actual = apply_transform(img_rgb, state)
    assert np.array_equal(actual, expected)


def test_eraser_strokes_whiten_target_area() -> None:
    template = np.full((100, 100), 40, dtype=np.uint8)
    stroke = EraserStroke(points=((0.5, 0.5), (0.6, 0.5)), radius=0.1)
    erased = apply_eraser_strokes(template, [stroke])

    assert erased[50, 55] == 255
    assert erased[5, 5] == 40


def test_stroke_coordinate_transforms() -> None:
    stroke = EraserStroke(points=((0.2, 0.4),), radius=0.05)

    rot = transform_strokes_rotate_cw([stroke], 1)
    assert rot[0].points[0] == pytest.approx((0.6, 0.2))

    flipped = transform_strokes_flip([stroke], horizontal=True)
    assert flipped[0].points[0] == pytest.approx((0.8, 0.4))

    cropped = transform_strokes_crop([stroke], CropRect(0.1, 0.2, 0.5, 0.5))
    assert len(cropped) == 1
    assert cropped[0].points[0] == pytest.approx((0.2, 0.4))
    assert cropped[0].radius == pytest.approx(0.1)
