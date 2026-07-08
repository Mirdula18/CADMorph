"""OBB detector training (R4, T020): bipartite-matching (DETR-style) set
prediction loss, from scratch on FR-025 fixture OBBs.

Data: random 256x256 crops of a single degraded raster image (v2's
*.png), ground truth from the matching *_obb.json (already in the
fixture corpus -- kind/cx/cy/w/h/angle_degrees per entity, in that
image's exact pixel frame, same synthgen-ground-truth provenance as
T017's masks). Unlike BIT, the detector takes ONE image, so no
alignment-by-construction trick is needed here.

Bipartite matching: standard DETR recipe (Carion et al. 2020) -- per
image, a [Q, M] cost matrix (classification cost + weighted L1 box cost
+ weighted L1 angle cost + weighted GIoU cost) solved via
scipy.optimize.linear_sum_assignment (already a pinned dependency), then
weighted cross-entropy (no-object class down-weighted) + L1 box/angle + 
GIoU loss on matched pairs only.

DESIGN CHOICE #1 (not a fidelity cut, but worth naming): training crops
are random full-page windows, not changed-region-only. R10's actual
deployment intent is changed-region-only detection (T018's BIT output
gates where the detector runs at inference), but T020 has no T018
dependency in tasks.md, and *_obb.json ground truth covers all v2
entities regardless of change status -- full-page crops are what's
actually available to train against at this stage. Reasonable
approximation (an entity looks the same whether or not its sheet
changed), but not literally T018's inference-time distribution.

Angle handling: simple L1 distance in radians, no wraparound-aware
metric. Fine for this fixture corpus (measured angle_degrees values are
all small, inherited from page skew of a few degrees at most) but not a
general solution near the +-pi/2 boundary -- flagging as a known gap,
not a silent one.

Validation standard (same as T017, raster/changemask_train.py): loss
curve that actually decreases, checkpoint round-trip verified
bit-identical from a fresh load at the pinned location, AND a
detector-appropriate collapse check on held-out data -- confidence
separation between Hungarian-matched and unmatched queries, plus mean
localization error (L1 distance, matched predicted box centers vs.
ground truth), not just "loss went down."
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from typing import NamedTuple

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy.optimize import linear_sum_assignment
from torch.utils.data import DataLoader, Dataset

from cadmorph.classify.model import save_pinned
from cadmorph.models import EntityKind
from cadmorph.raster.detect import ObbDetector

CROP_SIZE = 256
WEIGHTS_NAME = "obb_detector.pt"
NO_OBJECT_WEIGHT = 0.1
BOX_LOSS_WEIGHT = 5.0
ANGLE_LOSS_WEIGHT = 1.0
GIOU_LOSS_WEIGHT = 2.0


def box_cxcywh_to_xyxy(x):
    """
    Convert bounding boxes from (cx, cy, w, h) to (x1, y1, x2, y2).
    Args:
        x: Tensor of shape (N, 4) in (cx, cy, w, h)
    Returns:
        Tensor of shape (N, 4) in (x1, y1, x2, y2)
    """
    x_c, y_c, w, h = x.unbind(-1)
    b = [(x_c - 0.5 * w), (y_c - 0.5 * h),
         (x_c + 0.5 * w), (y_c + 0.5 * h)]
    return torch.stack(b, dim=-1)


def generalized_box_iou(boxes1, boxes2):
    """
    Both sets of boxes are expected to be in (x1, y1, x2, y2) format.
    Returns a [N, M] pairwise matrix, where N = len(boxes1), M = len(boxes2)
    """
    # degenerate boxes gives inf / nan results
    # so do an early check
    # area of boxes1
    area1 = (boxes1[:, 2] - boxes1[:, 0]) * (boxes1[:, 3] - boxes1[:, 1])
    area2 = (boxes2[:, 2] - boxes2[:, 0]) * (boxes2[:, 3] - boxes2[:, 1])
    # clamp to avoid zeros
    area1 = torch.clamp(area1, min=1e-7)
    area2 = torch.clamp(area2, min=1e-7)

    # inter
    lt = torch.max(boxes1[:, None, :2], boxes2[:, :2])  # [N,M,2]
    rb = torch.min(boxes1[:, None, 2:], boxes2[:, 2:])  # [N,M,2]

    wh = (rb - lt).clamp(min=0)  # [N,M,2]
    inter = wh[:, :, 0] * wh[:, :, 1]  # [N,M]

    union = area1[:, None] + area2 - inter
    union = torch.clamp(union, min=1e-7)

    iou = inter / union
    # convex hull
    ltt = torch.min(boxes1[:, None, :2], boxes2[:, :2])
    rbbr = torch.max(boxes1[:, None, 2:], boxes2[:, 2:])

    whh = (rbbr - ltt).clamp(min=0)  # [N,M,2]
    area = whh[:, :, 0] * whh[:, :, 1]
    area = torch.clamp(area, min=1e-7)

    giou = iou - (area - union) / area
    return giou


_KIND_TO_IDX = {k: i for i, k in enumerate(EntityKind.__args__)}

class _DetSample(NamedTuple):
    image: np.ndarray  # full page, uint8
    obbs: list[dict]  # raw *_obb.json entries: cx, cy, w, h (px), angle_degrees, kind


def _load_detection_sample(pair_dir: Path, tag: str) -> _DetSample:
    image = np.array(Image.open(pair_dir / "raster" / f"{tag}.png").convert("L"))
    obbs = json.loads((pair_dir / "raster" / f"{tag}_obb.json").read_text(encoding="utf-8"))
    return _DetSample(image, obbs)


class DetectionCropDataset(Dataset):
    """Random crop_size x crop_size crops; ground-truth OBBs whose center
    falls inside the crop are kept, shifted to crop-relative normalized
    (cx, cy, w, h) in [0,1] and angle in radians."""

    def __init__(
        self, samples: list[_DetSample], crops_per_sample: int, seed: int, crop_size: int = CROP_SIZE
    ) -> None:
        self._samples = samples
        self._crops_per_sample = crops_per_sample
        self._seed = seed
        self._crop_size = crop_size

    def __len__(self) -> int:
        return len(self._samples) * self._crops_per_sample

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, dict[str, torch.Tensor]]:
        sample_idx, _ = divmod(idx, self._crops_per_sample)
        sample = self._samples[sample_idx]
        rng = random.Random(self._seed * 100003 + idx)
        h, w = sample.image.shape
        cs = self._crop_size
        th, tw = min(cs, h), min(cs, w)
        y0 = rng.randint(0, h - th)
        x0 = rng.randint(0, w - tw)

        crop = sample.image[y0 : y0 + th, x0 : x0 + tw]
        if crop.shape != (cs, cs):
            padded = np.zeros((cs, cs), dtype=crop.dtype)
            padded[: crop.shape[0], : crop.shape[1]] = crop
            crop = padded

        boxes, angles, classes = [], [], []
        for obb in sample.obbs:
            cx, cy = obb["cx"] - x0, obb["cy"] - y0
            if not (0 <= cx < cs and 0 <= cy < cs):
                continue
            boxes.append([cx / cs, cy / cs, obb["w"] / cs, obb["h"] / cs])
            angles.append(math.radians(obb["angle_degrees"]))
            classes.append(_KIND_TO_IDX[obb["kind"]])

        image_t = torch.from_numpy(crop).float().unsqueeze(0) / 255.0
        target = {
            "boxes": torch.tensor(boxes, dtype=torch.float32).reshape(-1, 4),
            "angles": torch.tensor(angles, dtype=torch.float32).reshape(-1),
            "classes": torch.tensor(classes, dtype=torch.long).reshape(-1),
        }
        return image_t, target


def _collate(batch: list[tuple[torch.Tensor, dict]]) -> tuple[torch.Tensor, list[dict]]:
    images = torch.stack([item[0] for item in batch])
    targets = [item[1] for item in batch]
    return images, targets


def build_validation_dataset(
    fixtures_dir: Path,
    pair_ids: list[str],
    tags: list[str],
    seed: int = 0,
    crops_per_sample: int = 4,
    crop_size: int = CROP_SIZE,
) -> DetectionCropDataset:
    samples = [
        _load_detection_sample(fixtures_dir / pid, tag) for pid in pair_ids for tag in tags
    ]
    return DetectionCropDataset(samples, crops_per_sample=crops_per_sample, seed=seed, crop_size=crop_size)


def _match_one(
    class_logits: torch.Tensor, boxes: torch.Tensor, angles: torch.Tensor, target: dict
) -> tuple[np.ndarray, np.ndarray]:
    """Single image (no batch dim). Returns (query_idx, gt_idx); both
    empty if target has no boxes."""
    m = target["classes"].shape[0]
    if m == 0:
        return np.array([], dtype=int), np.array([], dtype=int)
    with torch.no_grad():
        probs = class_logits.softmax(-1)
        cost_class = -probs[:, target["classes"]]
        cost_box = torch.cdist(boxes, target["boxes"], p=1)
        cost_angle = torch.cdist(angles, target["angles"].unsqueeze(-1), p=1)
        # GIoU cost (axis-aligned, ignoring angle)
        boxes_xyxy = box_cxcywh_to_xyxy(boxes)
        target_boxes_xyxy = box_cxcywh_to_xyxy(target["boxes"])
        # generalized_box_iou returns [Q, M] matrix, we want 1 - giou as cost (lower is better)
        cost_giou = 1.0 - generalized_box_iou(boxes_xyxy, target_boxes_xyxy)
        cost = cost_class + BOX_LOSS_WEIGHT * cost_box + ANGLE_LOSS_WEIGHT * cost_angle + GIOU_LOSS_WEIGHT * cost_giou
    return linear_sum_assignment(cost.numpy())


def detection_loss(
    class_logits: torch.Tensor, boxes: torch.Tensor, angles: torch.Tensor, targets: list[dict]
) -> torch.Tensor:
    """class_logits/boxes/angles: batched [B,Q,...]. targets: list of B
    variable-length target dicts (DETR-style set prediction). Bipartite
    matching per image, then weighted CE (no-object down-weighted) + L1
    box + L1 angle + GIoU on matched pairs only."""
    b_size, n_queries, n_classes = class_logits.shape
    class_weight = torch.ones(n_classes)
    class_weight[-1] = NO_OBJECT_WEIGHT

    total_class_loss = torch.zeros(())
    total_box_loss = torch.zeros(())
    total_angle_loss = torch.zeros(())
    total_giou_loss = torch.zeros(())
    n_matched = 0
    for b in range(b_size):
        target = targets[b]
        row_ind, col_ind = _match_one(class_logits[b], boxes[b], angles[b], target)
        target_classes = torch.full((n_queries,), n_classes - 1, dtype=torch.long)
        if len(row_ind) > 0:
            target_classes[row_ind] = target["classes"][col_ind]
            matched_boxes = boxes[b][row_ind]
            matched_target_boxes = target["boxes"][col_ind]
            
            # Box L1 loss
            total_box_loss = total_box_loss + F.l1_loss(
                matched_boxes, matched_target_boxes, reduction="sum"
            )
            
            # Angle L1 loss
            total_angle_loss = total_angle_loss + F.l1_loss(
                angles[b][row_ind].squeeze(-1), target["angles"][col_ind], reduction="sum"
            )
            
            # GIoU loss
            pred_boxes_xyxy = box_cxcywh_to_xyxy(matched_boxes)
            target_boxes_xyxy = box_cxcywh_to_xyxy(matched_target_boxes)
            giou = generalized_box_iou(pred_boxes_xyxy, target_boxes_xyxy)
            giou_loss = 1.0 - giou.diagonal()
            total_giou_loss = total_giou_loss + giou_loss.sum()
            
            n_matched += len(row_ind)
        total_class_loss = total_class_loss + F.cross_entropy(
            class_logits[b], target_classes, weight=class_weight
        )

    class_loss = total_class_loss / b_size
    box_loss = total_box_loss / max(n_matched, 1)
    angle_loss = total_angle_loss / max(n_matched, 1)
    giou_loss = total_giou_loss / max(n_matched, 1)
    return class_loss + BOX_LOSS_WEIGHT * box_loss + ANGLE_LOSS_WEIGHT * angle_loss + GIOU_LOSS_WEIGHT * giou_loss


def train_validation_pass(
    dataset: DetectionCropDataset,
    epochs: int,
    batch_size: int,
    lr: float = 1e-3,
    seed: int = 0,
    n_queries: int = 10,
    model: ObbDetector | None = None,
) -> tuple[ObbDetector, list[float]]:
    """model: if given, CONTINUES training that model (warm-started
    optimizer, not resumed optimizer state) instead of constructing a
    fresh one -- lets a long run be accumulated across several shorter
    calls when a single call can't run to full convergence in one go."""
    torch.manual_seed(seed)
    if model is None:
        model = ObbDetector(base_channels=8, n_queries=n_queries, transformer_layers=1)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    loader = DataLoader(
        dataset, batch_size=batch_size, shuffle=True, collate_fn=_collate,
        generator=torch.Generator().manual_seed(seed),
    )
    epoch_losses: list[float] = []
    model.train()
    for _ in range(epochs):
        total, n = 0.0, 0
        for images, targets in loader:
            optimizer.zero_grad()
            class_logits, boxes, angles = model(images)
            loss = detection_loss(class_logits, boxes, angles, targets)
            loss.backward()
            optimizer.step()
            total += loss.item() * images.shape[0]
            n += images.shape[0]
        epoch_losses.append(total / n)
    return model, epoch_losses


def save_checkpoint(model: ObbDetector, directory: Path | None = None) -> str:
    return save_pinned(model, WEIGHTS_NAME, directory)


def train_production_checkpoint(
    fixtures_dir: Path | None = None,
    weights_dir: Path | None = None,
    pair_ids: list[str] | None = None,
    tags: tuple[str, ...] = ("dpi150_office-scan_rot0", "dpi150_worn_rot0"),
    epochs: int = 40,
    batch_size: int = 4,
    seed: int = 0,
) -> tuple[ObbDetector, list[float], str]:
    """Regenerate the pinned obb_detector.pt checkpoint. Defaults mirror
    T017's validated scale (pair001-pair015, 40 epochs) as a starting
    point -- NOT yet validated at this scale the way T017's config was;
    the loss-curve/checkpoint/collapse checks below are what determine if
    these defaults hold or need adjusting (same iterative process as
    T017, not assumed to transfer)."""
    from cadmorph.classify.model import models_dir

    fixtures_dir = fixtures_dir or (
        Path(__file__).resolve().parents[4] / "data" / "fixtures" / "002"
    )
    weights_dir = weights_dir or (models_dir() / "002")
    pair_ids = pair_ids or [f"pair{i:03d}" for i in range(1, 16)]

    dataset = build_validation_dataset(fixtures_dir, pair_ids, list(tags), seed=seed)
    model, losses = train_validation_pass(dataset, epochs=epochs, batch_size=batch_size, seed=seed)
    digest = save_checkpoint(model, directory=weights_dir)
    return model, losses, digest


if __name__ == "__main__":
    _model, _losses, _digest = train_production_checkpoint()
    print(f"trained {len(_losses)} epochs, final loss {_losses[-1]:.6f}, weights hash {_digest}")
