"""BIT (Bitemporal Image Transformer) change-mask architecture (R3, T016).

CNN backbone (compact ResNet-style, in-repo -- no torchvision dependency;
this codebase's classify/match modules use torch+torch_geometric only, so
adding torchvision for one backbone would be a new dependency decision,
not made here) + BIT's semantic tokenizer + a transformer encoder/decoder
over bitemporal tokens (Chen & Shi, "Remote Sensing Image Change Detection
with Transformers", 2021) + a conv change-mask head. Sized to the SC-008
CPU budget (R10: "ResNet18-class backbone"), operating on 512x512 tiles
per R3's tiled-inference design (T018).

ARCHITECTURE ONLY -- untrained, random init. Whether this network can
learn the change-detection task is what T017 (training) and T018/T023
(region-recall gates against ground truth) determine, not this module.
backend/tests/unit/test_changemask_architecture.py checks shapes/dtypes/
determinism/forward-pass-succeeds ONLY -- never accuracy. A passing smoke
test here means "the tensors flow through without crashing," nothing more.

Simplification note: base_channels/n_tokens/transformer depth below are
reasonable CPU-budget starting points (compact, matching R10's intent),
not calibrated -- T017/T029 may need to revisit them if training doesn't
converge or SC-008's wall-clock budget (T049) isn't met.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


class _ConvBNReLU(nn.Sequential):
    def __init__(self, in_ch: int, out_ch: int, stride: int = 1) -> None:
        super().__init__(
            nn.Conv2d(in_ch, out_ch, 3, stride=stride, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        )


class _ResBlock(nn.Module):
    def __init__(self, ch: int) -> None:
        super().__init__()
        self.conv1 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(ch)
        self.conv2 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(ch)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        identity = x
        out = F.relu(self.bn1(self.conv1(x)), inplace=True)
        out = self.bn2(self.conv2(out))
        return F.relu(out + identity, inplace=True)


class _CNNBackbone(nn.Module):
    """Compact ResNet18-CLASS backbone: stem (stride 4) + 2 stages (stride
    2 each, 1 residual block per stage) = stride 16 total. Deliberately
    NOT torchvision.models.resnet18 (see module docstring) -- matched in
    rough depth/capacity to R10's budget, not layer-for-layer."""

    def __init__(self, in_channels: int = 1, base_channels: int = 32) -> None:
        super().__init__()
        self.stem = nn.Sequential(
            _ConvBNReLU(in_channels, base_channels, stride=2),
            _ConvBNReLU(base_channels, base_channels, stride=2),
        )
        self.stage1 = nn.Sequential(
            _ConvBNReLU(base_channels, base_channels * 2, stride=2), _ResBlock(base_channels * 2)
        )
        self.stage2 = nn.Sequential(
            _ConvBNReLU(base_channels * 2, base_channels * 4, stride=2), _ResBlock(base_channels * 4)
        )
        self.out_channels = base_channels * 4

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.stage2(self.stage1(self.stem(x)))


class _Tokenizer(nn.Module):
    """BIT's semantic tokenizer: learned spatial attention pools the
    [B,C,H,W] feature map into n_tokens semantic tokens [B,n_tokens,C] --
    lets the transformer operate over a small fixed-size sequence instead
    of every spatial position (Chen & Shi 2021)."""

    def __init__(self, channels: int, n_tokens: int = 4) -> None:
        super().__init__()
        self.attn = nn.Conv2d(channels, n_tokens, kernel_size=1)

    def forward(self, feat: torch.Tensor) -> torch.Tensor:
        attn = self.attn(feat).flatten(2)  # [B, n_tokens, H*W]
        attn = torch.softmax(attn, dim=-1)
        flat = feat.flatten(2).transpose(1, 2)  # [B, H*W, C]
        return attn @ flat  # [B, n_tokens, C]


class BIT(nn.Module):
    def __init__(
        self,
        in_channels: int = 1,
        base_channels: int = 32,
        n_tokens: int = 4,
        transformer_layers: int = 2,
        transformer_heads: int = 4,
    ) -> None:
        super().__init__()
        self.backbone = _CNNBackbone(in_channels, base_channels)
        d_model = self.backbone.out_channels
        self.tokenizer = _Tokenizer(d_model, n_tokens)
        self.token_encoder = nn.TransformerEncoder(
            nn.TransformerEncoderLayer(d_model, transformer_heads, batch_first=True),
            num_layers=transformer_layers,
        )
        self.spatial_decoder = nn.TransformerDecoder(
            nn.TransformerDecoderLayer(d_model, transformer_heads, batch_first=True),
            num_layers=transformer_layers,
        )
        self.mask_head = nn.Sequential(
            nn.Conv2d(d_model * 2, base_channels, 3, padding=1),
            nn.ReLU(inplace=True),
            nn.Conv2d(base_channels, 1, 1),
        )

    def forward(self, image_a: torch.Tensor, image_b: torch.Tensor) -> torch.Tensor:
        """image_a/image_b: [B, 1, H, W] (512x512 tiles per R3). Returns
        raw change-mask logits [B, 1, H, W] -- caller applies sigmoid."""
        feat_a = self.backbone(image_a)  # [B, C, H/16, W/16]
        feat_b = self.backbone(image_b)
        tokens = torch.cat([self.tokenizer(feat_a), self.tokenizer(feat_b)], dim=1)  # [B, 2L, C]
        context = self.token_encoder(tokens)

        b, c, h, w = feat_a.shape
        seq_a = feat_a.flatten(2).transpose(1, 2)  # [B, H*W, C]
        seq_b = feat_b.flatten(2).transpose(1, 2)
        dec_a = self.spatial_decoder(seq_a, context).transpose(1, 2).reshape(b, c, h, w)
        dec_b = self.spatial_decoder(seq_b, context).transpose(1, 2).reshape(b, c, h, w)

        logits = self.mask_head(torch.cat([dec_a, dec_b], dim=1))  # [B, 1, H/16, W/16]
        return F.interpolate(logits, size=image_a.shape[-2:], mode="bilinear", align_corners=False)
