"""OBB detector: simplified DETR-family architecture + in-repo OBB
regression head (angle + box refine) (R4, T019).

CNN backbone (reuses raster/changemask.py's compact backbone) + a
transformer encoder-decoder over learned object queries (standard DETR:
Carion et al. 2020) + per-query class/box/angle heads.

SCOPE HONESTLY REDUCED: this is a SIMPLIFIED DETR, not a from-scratch
reimplementation of D-FINE's specific innovations (deformable attention,
fine-grained distribution-based box refinement, hybrid multi-scale
encoder) -- those are out of reach for one diff. research.md R4 names
D-FINE as the primary candidate but is explicit that "the commitment
point is the R4 validation gate, not this document: whichever candidate
passes the gate first is the design" -- and names MMRotate's Rotated-FCOS
as the fallback if the OBB-head variant misses its gate. If this
simplified architecture doesn't clear T020's gate, the documented next
step is that fallback, not a deeper D-FINE reimplementation attempt.

ARCHITECTURE ONLY -- untrained, random init. See
backend/tests/unit/test_detect_architecture.py for exactly what is and
isn't checked here: shapes/dtypes/determinism/forward-pass-succeeds only,
never detection accuracy.
"""

from __future__ import annotations

import torch
from torch import nn

from cadmorph.models import EntityKind
from cadmorph.raster.changemask import _CNNBackbone

N_KINDS = len(EntityKind.__args__)  # linework/text/dimension/symbol/hatch
_MAX_GRID_HW = 64 * 64  # positional-embedding cap: supports up to 1024x1024 input at stride 16


class ObbDetector(nn.Module):
    def __init__(
        self,
        in_channels: int = 1,
        base_channels: int = 32,
        n_queries: int = 50,
        transformer_layers: int = 3,
        transformer_heads: int = 4,
    ) -> None:
        super().__init__()
        self.backbone = _CNNBackbone(in_channels, base_channels)
        d_model = self.backbone.out_channels
        self.pos_embed = nn.Parameter(torch.zeros(1, _MAX_GRID_HW, d_model))
        self.encoder = nn.TransformerEncoder(
            nn.TransformerEncoderLayer(d_model, transformer_heads, batch_first=True),
            num_layers=transformer_layers,
        )
        self.query_embed = nn.Embedding(n_queries, d_model)
        self.decoder = nn.TransformerDecoder(
            nn.TransformerDecoderLayer(d_model, transformer_heads, batch_first=True),
            num_layers=transformer_layers,
        )
        self.class_head = nn.Linear(d_model, N_KINDS + 1)  # +1 = "no object" (DETR-style)
        self.box_head = nn.Linear(d_model, 4)  # normalized cx, cy, w, h
        self.angle_head = nn.Linear(d_model, 1)  # radians, bounded to [-pi/2, pi/2]

    def forward(self, image: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """image: [B, 1, H, W]. Returns (class_logits [B,Q,N_KINDS+1],
        boxes [B,Q,4] in [0,1], angles [B,Q,1] in radians)."""
        feat = self.backbone(image)  # [B, C, H/16, W/16]
        b, c, h, w = feat.shape
        if h * w > _MAX_GRID_HW:
            raise ValueError(f"input feature grid {h}x{w} exceeds the {_MAX_GRID_HW}-position cap")
        seq = feat.flatten(2).transpose(1, 2) + self.pos_embed[:, : h * w, :]
        memory = self.encoder(seq)

        queries = self.query_embed.weight.unsqueeze(0).expand(b, -1, -1)
        decoded = self.decoder(queries, memory)  # [B, n_queries, C]

        class_logits = self.class_head(decoded)
        boxes = self.box_head(decoded).sigmoid()
        angles = torch.tanh(self.angle_head(decoded)) * (torch.pi / 2)
        return class_logits, boxes, angles
