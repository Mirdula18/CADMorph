"""Quick test of GIoU implementation."""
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

from cadmorph.models import EntityKind
from cadmorph.raster.detect import ObbDetector

CROP_SIZE = 256
WEIGHTS_NAME = "obb_detector.pt"
NO_OBJECT_WEIGHT = 0.1
BOX_LOSS_WEIGHT = 5.0
ANGLE_LOSS_WEIGHT = 1.0
GIOU_LOSS_WEIGHT = 2.0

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


def box_cxcywh_to_xyxy(x):
    """Convert bounding boxes from (cx, cy, w, h) to (x1, y1, x2, y2)."""
    x_c, y_c, w, h = x.unbind(-1)
    b = [(x_c - 0.5 * w), (y_c - 0.5 * h),
         (x_c + 0.5 * w), (y_c + 0.5 * h)]
    return torch.stack(b, dim=-1)


def generalized_box_iou(boxes1, boxes2):
    """Compute GIoU between two sets of boxes in (x1, y1, x2, y2) format."""
    # degenerate boxes gives inf / nan results
    # so do an early check
    area1 = (boxes1[:, 2] - boxes1[:, 0]) * (boxes1[:, 3] - boxes1[:, 1])
    area2 = (boxes2[:, 2] - boxes2[:, 0]) * (boxes2[:, 3] - boxes2[:, 1])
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
    from cadmorph.classify.model import save_pinned
    return save_pinned(model, WEIGHTS_NAME, directory)


def compute_localization_error(model: ObbDetector, dataset: DetectionCropDataset, batch_size: int = 4) -> float:
    model.eval()
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, collate_fn=_collate)
    total_error = 0.0
    total_matched = 0
    with torch.no_grad():
        for images, targets in loader:
            class_logits, boxes, angles = model(images)
            b_size = images.shape[0]
            for b in range(b_size):
                target = targets[b]
                row_ind, col_ind = _match_one(class_logits[b], boxes[b], angles[b], target)
                if len(row_ind) > 0:
                    matched_boxes = boxes[b][row_ind]  # [M, 4] in (cx, cy, w, h) normalized
                    matched_target_boxes = target["boxes"][col_ind]  # [M, 4]
                    # Compute L1 distance of centers (cx, cy)
                    center_pred = matched_boxes[:, :2]  # [M, 2]
                    center_gt = matched_target_boxes[:, :2]  # [M, 2]
                    error = torch.abs(center_pred - center_gt).sum(dim=1)  # L1 distance per match
                    total_error += error.sum().item()
                    total_matched += len(row_ind)
    model.train()
    return total_error / max(total_matched, 1)


def main():
    """Quick test that everything works."""
    from cadmorph.classify.model import models_dir

    fixtures_dir = Path(__file__).resolve().parents[4] / "data" / "fixtures" / "002"
    weights_dir = models_dir() / "002"

    # Tiny test: just one pair, very few crops
    pair_ids = ["pair001"]
    tags = ("dpi150_office-scan_rot0",)

    # Build dataset
    dataset = build_validation_dataset(
        fixtures_dir, pair_ids, list(tags), seed=0, crops_per_sample=2
    )

    print(f"Dataset size: {len(dataset)} crops")

    # Test one forward pass
    model = ObbDetector(base_channels=8, n_queries=10, transformer_layers=1)
    images, targets = dataset[0]
    images = images.unsqueeze(0)  # Add batch dim
    targets = [targets]  # Make it a list
    
    print("Testing forward pass...")
    class_logits, boxes, angles = model(images)
    print(f"Class logits shape: {class_logits.shape}")
    print(f"Boxes shape: {boxes.shape}")
    print(f"Angles shape: {angles.shape}")
    
    print("Testing loss computation...")
    loss = detection_loss(class_logits, boxes, angles, targets)
    print(f"Loss: {loss.item()}")
    
    print("Testing matching...")
    row_ind, col_ind = _match_one(class_logits[0], boxes[0], angles[0], targets[0])
    print(f"Matched {len(row_ind)} pairs")
    
    print("Testing localization error computation...")
    error = compute_localization_error(model, dataset, batch_size=1)
    print(f"Localization error: {error}")
    
    print("All tests passed!")


if __name__ == "__main__":
    main()