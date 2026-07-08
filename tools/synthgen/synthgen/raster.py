"""Raster rendering, scan degradation, and raster ground truth (R9, FR-025).

Operates on vector pairs already produced by ``pairs.make_pair``: renders
pages to grayscale images, applies seeded scan-realistic degradation, and
emits the raster ground truth (change masks, oriented boxes, manifests)
that feature 002's model training and gates consume. Every degradation
draws its parameters from a seeded RNG recorded in the fixture's manifest,
so identical seeds reproduce identical output bytes (Constitution IV).

Geometry note: the point-rotation formula in ``rotate_point`` was verified
empirically against ``PIL.Image.rotate(angle, expand=True)`` (predicted vs.
actual marker-pixel position, coarse 90/180/270 degree and continuous-angle
skew cases) rather than derived from convention alone — PIL's sign/axis
handling under ``expand=True`` is easy to get backwards.
"""

from __future__ import annotations

import io
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fitz
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from synthgen.sheets import PAGE_H, PAGE_W

BASE_DPI = 72.0  # PDF points are 1/72 inch; PyMuPDF's page-space unit
COARSE_ROTATIONS = (0, 90, 180, 270)


@dataclass(frozen=True)
class DegradeProfile:
    name: str
    noise_sigma: tuple[float, float]
    salt_pepper_rate: tuple[float, float]
    blur_radius: tuple[float, float]
    skew_degrees: tuple[float, float]
    contrast: tuple[float, float]
    brightness: tuple[float, float]
    jpeg_quality: tuple[int, int] | None
    vignette_strength: tuple[float, float]
    speckle_count: tuple[int, int]
    banding_strength: tuple[float, float]


PROFILES: dict[str, DegradeProfile] = {
    "clean": DegradeProfile(
        "clean", (0, 0), (0, 0), (0, 0), (0, 0), (1.0, 1.0), (1.0, 1.0),
        None, (0, 0), (0, 0), (0, 0),
    ),
    "office-scan": DegradeProfile(
        "office-scan", (2, 6), (0.0001, 0.0008), (0.2, 0.6), (-1.5, 1.5),
        (0.9, 1.1), (0.95, 1.08), (85, 95), (0.0, 0.15), (0, 3), (0.0, 0.05),
    ),
    "worn": DegradeProfile(
        "worn", (5, 12), (0.0005, 0.002), (0.4, 1.0), (-3.0, 3.0),
        (0.75, 1.15), (0.85, 1.15), (70, 85), (0.1, 0.3), (2, 8), (0.03, 0.12),
    ),
    "harsh": DegradeProfile(
        "harsh", (10, 20), (0.001, 0.004), (0.8, 1.6), (-3.0, 3.0),
        (0.6, 1.2), (0.7, 1.25), (50, 70), (0.2, 0.45), (5, 15), (0.08, 0.2),
    ),
}


def render_page_image(pdf_path: str | Path, page_index: int, dpi: float) -> Image.Image:
    """Rasterize one PDF page to a grayscale PIL image at the given DPI."""
    doc = fitz.open(pdf_path)
    try:
        page = doc[page_index]
        zoom = dpi / BASE_DPI
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY)
        return Image.frombytes("L", (pix.width, pix.height), pix.samples).copy()
    finally:
        doc.close()


def rotate_point(dx: float, dy: float, angle_deg: float) -> tuple[float, float]:
    """Rotate (dx, dy) — relative to an image's center — by the same angle
    passed to ``PIL.Image.rotate``. Verified empirically (see module
    docstring); do not "fix" the signs without re-verifying against PIL.
    """
    t = math.radians(angle_deg)
    rx = dx * math.cos(t) + dy * math.sin(t)
    ry = -dx * math.sin(t) + dy * math.cos(t)
    return rx, ry


def _apply_geometry(img: Image.Image, coarse_rotation: int, skew_degrees: float) -> Image.Image:
    out = img
    if coarse_rotation:
        out = out.rotate(-coarse_rotation, expand=True, resample=Image.NEAREST)
    if skew_degrees:
        out = out.rotate(skew_degrees, expand=True, fillcolor=255, resample=Image.BICUBIC)
    return out


def transform_point_through_geometry(
    x: float, y: float, orig_size: tuple[int, int], coarse_rotation: int, skew_degrees: float,
    final_size: tuple[int, int],
) -> tuple[float, float]:
    """Map a canonical (pre-degradation) pixel coordinate to its position in
    the geometrically-degraded image, composing the coarse rotation and the
    continuous skew exactly as ``_apply_geometry`` applies them in sequence.
    """
    w, h = orig_size
    dx, dy = x - w / 2.0, y - h / 2.0
    dx, dy = rotate_point(dx, dy, -coarse_rotation)
    dx, dy = rotate_point(dx, dy, skew_degrees)
    fw, fh = final_size
    return dx + fw / 2.0, dy + fh / 2.0


def _apply_vignette(img: Image.Image, strength: float, rng: random.Random) -> Image.Image:
    if strength <= 0:
        return img
    w, h = img.size
    # np.ogrid (1D, broadcast) instead of np.mgrid (materializes two full
    # h*w int64 arrays) — measured ~5.4x faster at 400 DPI (0.88s vs 4.77s).
    yy, xx = np.ogrid[0:h, 0:w]
    cx, cy = w * rng.uniform(0.4, 0.6), h * rng.uniform(0.4, 0.6)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    max_dist = math.sqrt(cx**2 + cy**2) or 1.0
    falloff = 1.0 - strength * (dist / max_dist) ** 2
    arr = np.asarray(img, dtype=np.float64) * falloff
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _apply_speckle(img: Image.Image, count: int, rng: random.Random) -> Image.Image:
    if count <= 0:
        return img
    arr = np.asarray(img).copy()
    h, w = arr.shape
    for _ in range(count):
        cx, cy = rng.randint(0, w - 1), rng.randint(0, h - 1)
        r = rng.randint(2, 8)
        y0, y1 = max(0, cy - r), min(h, cy + r)
        x0, x1 = max(0, cx - r), min(w, cx + r)
        arr[y0:y1, x0:x1] = rng.choice([0, 255])
    return Image.fromarray(arr)


def _apply_banding(img: Image.Image, strength: float, rng: random.Random) -> Image.Image:
    if strength <= 0:
        return img
    arr = np.asarray(img, dtype=np.float64)
    h = arr.shape[0]
    period = rng.uniform(6, 14)
    phase = rng.uniform(0, 2 * math.pi)
    rows = np.arange(h)
    modulation = 1.0 + strength * np.sin(2 * math.pi * rows / period + phase)
    return Image.fromarray(np.clip(arr * modulation[:, None], 0, 255).astype(np.uint8))


def _apply_noise(img: Image.Image, sigma: float, sp_rate: float, rng: random.Random) -> Image.Image:
    """Gaussian + salt-pepper noise. Salt-pepper is vectorized via a
    numpy Generator seeded from ``rng`` — a pure-Python per-pixel loop here
    was the dominant cost at 400 DPI/harsh profile (~60k iterations),
    measured at ~50s for a single pair's DPI x profile grid."""
    arr = np.asarray(img, dtype=np.float64)
    if sigma > 0:
        sub_seed = rng.randint(0, 2**31 - 1)
        arr = arr + np.random.default_rng(sub_seed).normal(0, sigma, arr.shape)
    if sp_rate > 0:
        h, w = arr.shape
        n = int(sp_rate * h * w)
        sub_seed = rng.randint(0, 2**31 - 1)
        npy_rng = np.random.default_rng(sub_seed)
        ys, xs = npy_rng.integers(0, h, size=n), npy_rng.integers(0, w, size=n)
        arr[ys, xs] = npy_rng.choice([0, 255], size=n)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _apply_jpeg_roundtrip(img: Image.Image, quality: int) -> Image.Image:
    buf = io.BytesIO()
    img.convert("L").save(buf, format="JPEG", quality=quality)
    buf.seek(0)
    return Image.open(buf).convert("L").copy()


def degrade(
    img: Image.Image, profile_name: str, seed: int, coarse_rotation: int = 0
) -> tuple[Image.Image, dict[str, Any]]:
    """Apply a named degradation profile with a seeded RNG.

    Returns ``(degraded_image, params)`` where ``params`` records every
    drawn value (including the two geometry parameters, ``coarse_rotation``
    and ``skew_degrees``) — sufficient to reproduce the output exactly from
    the same seed, and for callers to keep a mask/OBB pixel-aligned with
    this image via ``transform_point_through_geometry``.
    """
    if coarse_rotation not in COARSE_ROTATIONS:
        raise ValueError(f"coarse_rotation must be one of {COARSE_ROTATIONS}")
    profile = PROFILES[profile_name]
    rng = random.Random(seed)
    orig_size = img.size

    skew = rng.uniform(*profile.skew_degrees)
    out = _apply_geometry(img, coarse_rotation, skew)
    params: dict[str, Any] = {
        "profile": profile_name, "seed": seed,
        "orig_size": list(orig_size), "final_size": list(out.size),
        "coarse_rotation": coarse_rotation, "skew_degrees": skew,
    }

    blur_r = rng.uniform(*profile.blur_radius)
    params["blur_radius"] = blur_r
    if blur_r > 0:
        out = out.filter(ImageFilter.GaussianBlur(blur_r))

    contrast, brightness = rng.uniform(*profile.contrast), rng.uniform(*profile.brightness)
    params["contrast"], params["brightness"] = contrast, brightness
    out = ImageEnhance.Brightness(ImageEnhance.Contrast(out).enhance(contrast)).enhance(brightness)

    vignette = rng.uniform(*profile.vignette_strength)
    params["vignette_strength"] = vignette
    out = _apply_vignette(out, vignette, rng)

    banding = rng.uniform(*profile.banding_strength)
    params["banding_strength"] = banding
    out = _apply_banding(out, banding, rng)

    speckle_n = rng.randint(*profile.speckle_count)
    params["speckle_count"] = speckle_n
    out = _apply_speckle(out, speckle_n, rng)

    noise_sigma, sp_rate = rng.uniform(*profile.noise_sigma), rng.uniform(*profile.salt_pepper_rate)
    params["noise_sigma"], params["salt_pepper_rate"] = noise_sigma, sp_rate
    out = _apply_noise(out, noise_sigma, sp_rate, rng)

    if profile.jpeg_quality is not None:
        quality = rng.randint(*profile.jpeg_quality)
        params["jpeg_quality"] = quality
        out = _apply_jpeg_roundtrip(out, quality)
    else:
        params["jpeg_quality"] = None

    return out, params


def _sheet_to_pixel(bbox: tuple[float, float, float, float], dpi: float) -> tuple[int, int, int, int]:
    zoom = dpi / BASE_DPI
    x0, y0, x1, y1 = bbox
    return int(x0 * zoom), int(y0 * zoom), int(x1 * zoom), int(y1 * zoom)


def make_change_mask(
    expected_changes: list[dict[str, Any]], image_size: tuple[int, int], dpi: float
) -> np.ndarray:
    """Binary per-pixel change mask (canonical, pre-degradation frame) from
    ``expected_changes``' ``anchor_bbox`` (already in the v2 export frame —
    see ``pairs._export_frame``)."""
    w, h = image_size
    mask = np.zeros((h, w), dtype=np.uint8)
    for change in expected_changes:
        x0, y0, x1, y1 = _sheet_to_pixel(tuple(change["anchor_bbox"]), dpi)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 > x0 and y1 > y0:
            mask[y0:y1, x0:x1] = 255
    return mask


def warp_mask_like(mask: np.ndarray, params: dict[str, Any]) -> np.ndarray:
    """Apply the SAME geometry recorded in a ``degrade()`` params dict to a
    binary mask, keeping mask and degraded image pixel-aligned. NEAREST-only
    (never blur/noise/etc.) — a mask must stay binary."""
    img = Image.fromarray(mask)
    out = img
    if params["coarse_rotation"]:
        out = out.rotate(-params["coarse_rotation"], expand=True, resample=Image.NEAREST)
    if params["skew_degrees"]:
        out = out.rotate(params["skew_degrees"], expand=True, fillcolor=0, resample=Image.NEAREST)
    arr = np.asarray(out)
    return (arr > 127).astype(np.uint8) * 255


def annotate_supra_annotation(entity_records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flag entities exceeding 1.5x the median annotation (text/dimension)
    text height on the sheet — the SC-002 size threshold (spec
    clarification M5), referenced by T018 and T030.

    Text bboxes are string-length-inflated in width (a long dimension
    string is not physically "larger" than a short one — the same pitfall
    001's ``displacement()`` handles for moved-vs-edited detection), so
    text/dimension entities are judged on HEIGHT (font-size-driven,
    string-length-invariant) while linework is judged on its bbox long
    edge (linework is frequently a near-zero-height horizontal/vertical
    line, so its long edge is the meaningful geometric extent).
    """
    text_heights = [
        rec["bbox"][3] - rec["bbox"][1] for rec in entity_records if rec["kind"] in ("text", "dimension")
    ]
    threshold = 1.5 * (float(np.median(text_heights)) if text_heights else 1.0)
    out = []
    for rec in entity_records:
        if rec["kind"] in ("text", "dimension"):
            size = rec["bbox"][3] - rec["bbox"][1]
        else:
            size = max(rec["bbox"][2] - rec["bbox"][0], rec["bbox"][3] - rec["bbox"][1])
        out.append({**rec, "supra_annotation": size > threshold})
    return out


def make_oriented_boxes(
    entity_records: list[dict[str, Any]], dpi: float, page_rotation_degrees: float = 0.0
) -> list[dict[str, Any]]:
    """Per-entity oriented boxes for detector training (R4): (cx, cy, w, h)
    in the entity's own (unrotated) frame, plus ``angle`` = the total page
    rotation actually applied. This is exact, not inferred — synthetic
    entities are axis-aligned by construction and the page underwent
    exactly ``page_rotation_degrees`` of rigid rotation, so the entity's
    true orientation in the degraded image is exactly that angle."""
    boxes = []
    for rec in entity_records:
        x0, y0, x1, y1 = rec["bbox"]
        px0, py0, px1, py1 = _sheet_to_pixel((x0, y0, x1, y1), dpi)
        boxes.append(
            {
                "uid": rec["uid"],
                "kind": rec["kind"],
                "semantic": rec["semantic"],
                "cx": (px0 + px1) / 2.0,
                "cy": (py0 + py1) / 2.0,
                "w": max(px1 - px0, 1),
                "h": max(py1 - py0, 1),
                "angle_degrees": page_rotation_degrees,
                "supra_annotation": rec.get("supra_annotation", False),
            }
        )
    return boxes


def transform_oriented_boxes(
    boxes: list[dict[str, Any]], orig_size: tuple[int, int], params: dict[str, Any]
) -> list[dict[str, Any]]:
    """Re-express canonical OBBs in a degraded variant's pixel frame using
    the exact geometry recorded in ``params`` (see ``degrade``)."""
    out = []
    for box in boxes:
        cx, cy = transform_point_through_geometry(
            box["cx"], box["cy"], orig_size,
            params["coarse_rotation"], params["skew_degrees"], tuple(params["final_size"]),
        )
        out.append(
            {
                **box, "cx": cx, "cy": cy,
                "angle_degrees": (params["coarse_rotation"] + params["skew_degrees"]) % 360,
            }
        )
    return out


DECORATION_STYLES = (
    "thin_border", "thick_border", "thick_border_compass", "filled_titleblock", "heavy_decoration",
    "elaborate_titleblock",
)


def _draw_decoration(page: fitz.Page, style: str) -> None:
    """Draw the decorative vector content for a given density level onto an
    otherwise-raster page. ``thin_border`` is the ORIGINAL H1 fixture
    (unchanged, so the existing negligible-ink test keeps passing); the
    others progressively add more realistic "drawing-adjacent" vector
    decoration (thicker strokes, a compass rose, a filled title block) to
    stress-test whether ink-coverage alone still separates a decorated
    scan from a genuine vector drawing.
    """
    if style not in DECORATION_STYLES:
        raise ValueError(f"unknown decoration_style {style!r}; known: {DECORATION_STYLES}")

    thick_styles = ("thick_border", "thick_border_compass", "heavy_decoration", "elaborate_titleblock")
    filled_styles = ("filled_titleblock", "heavy_decoration", "elaborate_titleblock")
    compass_styles = ("thick_border_compass", "heavy_decoration", "elaborate_titleblock")

    border_width = 3.0 if style in thick_styles else 0.75
    page.draw_rect(fitz.Rect(10, 10, PAGE_W - 10, PAGE_H - 10), color=(0, 0, 0), width=border_width)

    title_rect = fitz.Rect(PAGE_W - 160, PAGE_H - 60, PAGE_W - 10, PAGE_H - 10)
    if style in filled_styles:
        page.draw_rect(title_rect, color=(0, 0, 0), fill=(0.85, 0.85, 0.85), width=border_width)
    else:
        page.draw_rect(title_rect, color=(0, 0, 0), width=border_width)
    page.insert_text((PAGE_W - 150, PAGE_H - 30), "SHEET A-101 (SCAN)", fontsize=8)

    if style in compass_styles:
        # A compass rose / north arrow: stroked circle + four ticks —
        # common genuine decoration on architectural/civil sheets.
        center, radius = fitz.Point(60, 60), 25.0
        page.draw_circle(center, radius, color=(0, 0, 0), width=1.5)
        for dx, dy in ((0, -radius - 8), (0, radius + 8), (-radius - 8, 0), (radius + 8, 0)):
            page.draw_line(center, fitz.Point(center.x + dx, center.y + dy), color=(0, 0, 0), width=1.5)

    if style in ("heavy_decoration", "elaborate_titleblock"):
        # Filled corner "logo" blocks — solid fill contributes far more ink
        # per unit area than any stroke.
        for x, y in ((20, 20), (PAGE_W - 55, 20)):
            page.draw_rect(
                fitz.Rect(x, y, x + 35, y + 25), color=(0, 0, 0), fill=(0.5, 0.5, 0.5), width=1.0
            )

    if style == "elaborate_titleblock":
        # Adversarial addition, per review: a multi-cell revision-table
        # grid, each cell its own vector path (real architectural title
        # blocks ARE built this way) — tests whether decoration complexity
        # alone, with no genuine drawing content, can push the OBJECT-COUNT
        # signal toward genuine-page range, not just ink coverage.
        grid_x0, grid_y0 = PAGE_W - 160, PAGE_H - 160
        cols, rows = 4, 6
        cell_w, cell_h = 150 / cols, 100 / rows
        for r in range(rows):
            for c in range(cols):
                cell_rect = fitz.Rect(
                    grid_x0 + c * cell_w, grid_y0 + r * cell_h,
                    grid_x0 + (c + 1) * cell_w, grid_y0 + (r + 1) * cell_h,
                )
                page.draw_rect(cell_rect, color=(0, 0, 0), width=0.5)
        for c, label in enumerate(("REV", "DATE", "BY", "CHK")):
            page.insert_text((grid_x0 + c * cell_w + 2, grid_y0 + cell_h - 3), label, fontsize=5)
        # Scale/grid tick marks along the top border.
        for i in range(12):
            tx = 10 + i * (PAGE_W - 20) / 11
            page.draw_line(fitz.Point(tx, 10), fitz.Point(tx, 16), color=(0, 0, 0), width=0.5)


def make_decorative_vector_scan(
    source_pdf: str | Path, page_index: int, out_pdf: str | Path, *, dpi: float = 150.0, seed: int = 1,
    decoration_style: str = "thin_border",
) -> Path:
    """A scan wrapped in decorative vector content (border, title block,
    and — at higher ``decoration_style`` densities — a compass rose and/or
    filled title-block logo).

    ``validate.py``'s presence check (``get_drawings() or get_text()``)
    would see this page as vector-usable; T011's measurable floor (ink
    coverage / entity count, not mere presence) must instead route it to
    the RASTER path, because the actual drawing content is the embedded
    raster image, not the decoration — this is the fixture family that
    exercises exactly that (spec analysis finding H1). ``decoration_style``
    lets the floor be calibrated against progressively heavier decoration
    rather than a single thin-border sample.
    """
    out_pdf = Path(out_pdf)
    img = render_page_image(source_pdf, page_index, dpi)
    degraded, _ = degrade(img, "office-scan", seed)
    buf = io.BytesIO()
    degraded.convert("L").save(buf, format="PNG")
    png_bytes = buf.getvalue()

    doc = fitz.open()
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    page.insert_image(fitz.Rect(0, 0, PAGE_W, PAGE_H), stream=png_bytes)
    _draw_decoration(page, decoration_style)
    doc.set_metadata({})
    doc.save(out_pdf, deflate=True, no_new_id=True)
    doc.close()
    return out_pdf


def make_null_pair(
    source_pdf: str | Path, page_index: int, out_dir: str | Path, *, dpi: float, profile: str,
    seed_a: int, seed_b: int,
) -> Path:
    """Two independent degradation draws of the SAME sheet, no mutations —
    the SC-003 measurement instrument (scanner noise must not read as
    change)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img = render_page_image(source_pdf, page_index, dpi)
    a, params_a = degrade(img, profile, seed_a)
    b, params_b = degrade(img, profile, seed_b)
    a.save(out / "scan_a.png")
    b.save(out / "scan_b.png")
    manifest = {
        "kind": "null_pair", "dpi": dpi, "profile": profile,
        "seed_a": seed_a, "seed_b": seed_b,
        "params_a": params_a, "params_b": params_b,
        "expected_changes": [],
    }
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path


def make_raster_variant(
    pair_dir: str | Path, *, dpi_list: list[float], profiles: list[str], seed: int,
    coarse_rotations: list[int] | None = None,
) -> Path:
    """Render v2 of an existing vector pair (from ``pairs.make_pair``)
    across a DPI x degradation-profile x coarse-rotation grid, plus a
    pixel-aligned change mask and oriented boxes for every variant
    (R9/FR-025).

    Safe to call more than once on the same ``pair_dir`` (e.g., a base
    DPI x profile grid, then a targeted rotation pass) — the manifest is
    APPENDED to (deduped by tag), never overwritten, so a later call
    cannot silently erase an earlier call's variant records."""
    pair_dir = Path(pair_dir)
    answer_key = json.loads((pair_dir / "answer-key.json").read_text(encoding="utf-8"))
    entities_v2 = json.loads((pair_dir / "entities-v2.json").read_text(encoding="utf-8"))
    entities_v2 = annotate_supra_annotation(entities_v2)
    (pair_dir / "entities-v2.json").write_text(
        json.dumps(entities_v2, indent=2, sort_keys=True), encoding="utf-8"
    )

    raster_dir = pair_dir / "raster"
    raster_dir.mkdir(exist_ok=True)
    rng = random.Random(seed)
    coarse_rotations = coarse_rotations or [0]
    variants: list[dict[str, Any]] = []

    for dpi in dpi_list:
        base_img = render_page_image(pair_dir / "v2.pdf", 0, dpi)
        canonical_mask = make_change_mask(answer_key["expected_changes"], base_img.size, dpi)
        canonical_obbs = make_oriented_boxes(entities_v2, dpi)
        for profile in profiles:
            for rotation in coarse_rotations:
                variant_seed = rng.randint(0, 2**31 - 1)
                degraded, params = degrade(base_img, profile, variant_seed, coarse_rotation=rotation)
                tag = f"dpi{int(dpi)}_{profile}_rot{rotation}"
                degraded.save(raster_dir / f"{tag}.png")

                warped_mask = warp_mask_like(canonical_mask, params)
                Image.fromarray(warped_mask).save(raster_dir / f"{tag}_mask.png")

                warped_obbs = transform_oriented_boxes(canonical_obbs, base_img.size, params)
                (raster_dir / f"{tag}_obb.json").write_text(
                    json.dumps(warped_obbs, indent=2, sort_keys=True), encoding="utf-8"
                )
                variants.append({"tag": tag, "dpi": dpi, **params})

    manifest_path = raster_dir / "manifest.json"
    if manifest_path.exists():
        prev = json.loads(manifest_path.read_text(encoding="utf-8"))
        prev_variants = {v["tag"]: v for v in prev["variants"]}
        prev_variants.update({v["tag"]: v for v in variants})
        variants = sorted(prev_variants.values(), key=lambda v: v["tag"])
        dpi_list = sorted(set(prev["dpi_list"]) | set(dpi_list))
        profiles = sorted(set(prev["profiles"]) | set(profiles))
        coarse_rotations = sorted(set(prev["coarse_rotations"]) | set(coarse_rotations))

    manifest = {
        "seed": seed, "dpi_list": dpi_list, "profiles": profiles,
        "coarse_rotations": coarse_rotations, "variants": variants,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest_path
