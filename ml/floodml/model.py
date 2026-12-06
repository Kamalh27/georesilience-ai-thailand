"""Classifier heads on top of frozen OlmoEarth embeddings.

EmbUNet      U-Net style decoder: 40 m OlmoEarth tokens are fused with a shallow full-resolution
             SAR encoder through skip connections and upsampled back to the 10 m grid.
LinearProbe  1x1 conv on the tokens + bilinear upsampling (embedding-quality baseline / ablation).
"""

from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F


def conv_block(cin: int, cout: int) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(cin, cout, 3, padding=1, bias=False),
        nn.BatchNorm2d(cout),
        nn.ReLU(inplace=True),
        nn.Conv2d(cout, cout, 3, padding=1, bias=False),
        nn.BatchNorm2d(cout),
        nn.ReLU(inplace=True),
    )


class EmbUNet(nn.Module):
    """emb [B, D, H/4, W/4] + sar [B, C, H, W] -> water logits [B, 1, H, W]."""

    def __init__(self, emb_dim: int = 128, sar_ch: int = 2, width: int = 32, patch_size: int = 4) -> None:
        super().__init__()
        assert patch_size == 4, "decoder is built for patch_size=4 (two x2 upsampling stages)"
        w = width
        # full-resolution SAR encoder (skip connections)
        self.s0 = conv_block(sar_ch, w)              # 1/1
        self.s1 = conv_block(w, 2 * w)               # 1/2
        self.s2 = conv_block(2 * w, 2 * w)           # 1/4
        # embedding branch with a 1/8 bottleneck for wider spatial context
        self.e_in = nn.Sequential(nn.Conv2d(emb_dim, 4 * w, 1), nn.BatchNorm2d(4 * w), nn.ReLU(inplace=True))
        self.e_down = conv_block(4 * w, 4 * w)       # 1/8
        self.e_up = nn.ConvTranspose2d(4 * w, 4 * w, 2, stride=2)
        # decoder
        self.d2 = conv_block(4 * w + 4 * w + 2 * w, 4 * w)   # 1/4 : emb + up(bottleneck) + sar skip
        self.u1 = nn.ConvTranspose2d(4 * w, 2 * w, 2, stride=2)
        self.d1 = conv_block(2 * w + 2 * w, 2 * w)           # 1/2
        self.u0 = nn.ConvTranspose2d(2 * w, w, 2, stride=2)
        self.d0 = conv_block(w + w, w)                       # 1/1
        self.out = nn.Conv2d(w, 1, 1)

    def forward(self, emb: torch.Tensor, sar: torch.Tensor) -> torch.Tensor:
        s0 = self.s0(sar)
        s1 = self.s1(F.max_pool2d(s0, 2))
        s2 = self.s2(F.max_pool2d(s1, 2))
        e = self.e_in(emb.float())
        e = F.interpolate(e, size=s2.shape[-2:], mode="nearest") if e.shape[-2:] != s2.shape[-2:] else e
        b = self.e_up(self.e_down(F.max_pool2d(e, 2, ceil_mode=True)))
        b = b[..., : e.shape[-2], : e.shape[-1]]
        if b.shape[-2:] != e.shape[-2:]:
            b = F.pad(b, (0, e.shape[-1] - b.shape[-1], 0, e.shape[-2] - b.shape[-2]))
        x = self.d2(torch.cat([e, b, s2], 1))
        x = self.d1(torch.cat([self._fit(self.u1(x), s1), s1], 1))
        x = self.d0(torch.cat([self._fit(self.u0(x), s0), s0], 1))
        return self.out(x)

    @staticmethod
    def _fit(x: torch.Tensor, ref: torch.Tensor) -> torch.Tensor:
        if x.shape[-2:] == ref.shape[-2:]:
            return x
        return F.interpolate(x, size=ref.shape[-2:], mode="bilinear", align_corners=False)


class LinearProbe(nn.Module):
    def __init__(self, emb_dim: int = 128, **_: object) -> None:
        super().__init__()
        self.proj = nn.Conv2d(emb_dim, 1, 1)

    def forward(self, emb: torch.Tensor, sar: torch.Tensor) -> torch.Tensor:
        return F.interpolate(self.proj(emb.float()), size=sar.shape[-2:], mode="bilinear", align_corners=False)


HEADS = {"embunet": EmbUNet, "linear": LinearProbe}


def build_head(kind: str, emb_dim: int, sar_ch: int = 2) -> nn.Module:
    return HEADS[kind](emb_dim=emb_dim, sar_ch=sar_ch)


def save_head(path, model: nn.Module, kind: str, meta: dict) -> None:
    torch.save({"kind": kind, "state_dict": model.state_dict(), "meta": meta}, path)


def load_head(path, device: torch.device | str = "cpu") -> tuple[nn.Module, dict]:
    ck = torch.load(path, map_location=device, weights_only=False)
    meta = ck["meta"]
    model = build_head(ck["kind"], meta["emb_dim"], meta.get("sar_ch", 2))
    model.load_state_dict(ck["state_dict"])
    return model.to(device).eval(), {**meta, "kind": ck["kind"]}


def sar_features(vv_db: torch.Tensor, vh_db: torch.Tensor) -> torch.Tensor:
    """Full-resolution SAR skip input, scaled like OlmoEarth's computed normalisation."""
    vv = (vv_db.clamp(-50, 1) - (-11.65 - 2 * 10.84)) / (4 * 10.84)
    vh = (vh_db.clamp(-50, 1) - (-17.75 - 2 * 10.22)) / (4 * 10.22)
    return torch.stack([vv, vh], 1)
