"""OlmoEarth (Ai2) Sentinel-1 encoder wrapper.

Turns Sentinel-1 VV/VH backscatter (dB) into dense, per-patch OlmoEarth embeddings.

Verified against olmoearth-pretrain 0.1.x:
  * modality ``sentinel1`` has one band set ``[vv, vh]``, input in dB,
  * sample tensors are [B, H, W, T, C]; masks are [B, H, W, T, n_band_sets],
  * timestamps are [B, T, 3] = (day, month0, year),
  * ``model.encoder(sample, patch_size=p, fast_pass=True)["tokens_and_masks"].sentinel1``
    returns [B, H/p, W/p, T, 1, D] (D = 128 for the Nano models).
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import torch

from .config import settings

S1_DB_MIN, S1_DB_MAX = -50.0, 1.0


def pick_device(prefer: str | None = None) -> torch.device:
    if prefer:
        return torch.device(prefer)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def normalize_s1_db(s1_db: np.ndarray) -> np.ndarray:
    """OlmoEarth 'computed' normalisation for sentinel1 (mean +/- 2 std -> 0..1). Last axis = (vv, vh)."""
    from olmoearth_pretrain.data.constants import Modality
    from olmoearth_pretrain.data.normalize import Normalizer, Strategy

    x = np.clip(np.nan_to_num(s1_db, nan=-25.0), S1_DB_MIN, S1_DB_MAX)
    return Normalizer(Strategy.COMPUTED).normalize(Modality.SENTINEL1, x).astype("float32")


@dataclass
class EncoderInfo:
    model_id: str
    patch_size: int
    dim: int


class OlmoEarthS1Encoder:
    """Dense OlmoEarth embeddings for arbitrarily large Sentinel-1 rasters (tiled, overlap-averaged)."""

    def __init__(
        self,
        model_id: str | None = None,
        patch_size: int | None = None,
        tile: int | None = None,
        device: str | None = None,
    ) -> None:
        from olmoearth_pretrain.model_loader import ModelID, load_model_from_id

        self.model_id = model_id or settings.olmoearth_model
        self.patch_size = patch_size or settings.patch_size
        self.tile = tile or settings.embed_tile
        assert self.tile % self.patch_size == 0
        self.device = pick_device(device)
        self.model = load_model_from_id(ModelID[self.model_id]).eval()
        try:
            self.model.to(self.device)
            self._probe()
        except Exception:  # some ops are not implemented on MPS: fall back to CPU
            self.device = torch.device("cpu")
            self.model.to(self.device)
            self._probe()

    @property
    def info(self) -> EncoderInfo:
        return EncoderInfo(self.model_id, self.patch_size, self.dim)

    def _probe(self) -> None:
        x = np.full((1, self.tile, self.tile, 1, 2), -15.0, dtype="float32")
        out = self._forward(normalize_s1_db(x), [[dt.date(2025, 1, 1)]])
        self.dim = int(out.shape[-1])

    def _forward(self, s1_norm: np.ndarray, dates: list[list[dt.date]]) -> torch.Tensor:
        """s1_norm [B, H, W, T, 2] normalised -> tokens [B, H/p, W/p, T, D]."""
        from olmoearth_pretrain.datatypes import MaskedOlmoEarthSample, MaskValue

        x = torch.from_numpy(s1_norm).to(self.device)
        b, h, w, t, _ = x.shape
        mask = torch.full((b, h, w, t, 1), MaskValue.ONLINE_ENCODER.value, dtype=torch.float32, device=self.device)
        ts = torch.tensor([[[d.day, d.month - 1, d.year] for d in row] for row in dates], dtype=torch.long, device=self.device)
        sample = MaskedOlmoEarthSample(timestamps=ts, sentinel1=x, sentinel1_mask=mask)
        with torch.no_grad():
            out = self.model.encoder(sample, patch_size=self.patch_size, fast_pass=True)
        return out["tokens_and_masks"].sentinel1[:, :, :, :, 0, :]  # drop band-set axis

    @torch.no_grad()
    def encode_chips(self, s1_db: np.ndarray, dates: list[list[dt.date]]) -> np.ndarray:
        """Batch of chips whose size equals ``self.tile``. s1_db [B, H, W, T, 2] -> [B, D, H/p, W/p, T] float16."""
        tok = self._forward(normalize_s1_db(s1_db), dates)
        return tok.permute(0, 4, 1, 2, 3).half().cpu().numpy()

    @torch.no_grad()
    def encode_raster(
        self,
        s1_db: np.ndarray,
        dates: list[dt.date],
        stride: int | None = None,
        batch: int = 16,
        progress=None,
    ) -> np.ndarray:
        """Embed a full raster.

        s1_db: [T, H, W, 2] (dB). Returns [T, D, ceil(H/p), ceil(W/p)] float16, overlapping
        tiles averaged in token space so there are no hard seams.
        """
        p, tile = self.patch_size, self.tile
        stride = stride or settings.embed_stride
        t, h, w, _ = s1_db.shape
        # pad to a multiple of stride that fully covers the raster with whole tiles
        def _pad_len(n: int) -> int:
            if n <= tile:
                return tile
            k = int(np.ceil((n - tile) / stride))
            return tile + k * stride

        H, W = _pad_len(h), _pad_len(w)
        padded = np.full((t, H, W, 2), np.nan, dtype="float32")
        padded[:, :h, :w] = s1_db
        # fill nodata with per-band median so the encoder sees plausible values
        for c in range(2):
            med = np.nanmedian(s1_db[..., c]) if np.isfinite(s1_db[..., c]).any() else -15.0
            band = padded[..., c]
            band[~np.isfinite(band)] = med
        x = normalize_s1_db(padded)

        acc = np.zeros((t, self.dim, H // p, W // p), dtype="float32")
        cnt = np.zeros((H // p, W // p), dtype="float32")
        origins = [(y, x0) for y in range(0, H - tile + 1, stride) for x0 in range(0, W - tile + 1, stride)]
        for i in range(0, len(origins), batch):
            chunk = origins[i : i + batch]
            arr = np.stack([x[:, y : y + tile, x0 : x0 + tile].transpose(1, 2, 0, 3) for y, x0 in chunk])
            tok = self._forward(arr, [dates] * len(chunk)).float().cpu().numpy()  # [b, h', w', T, D]
            for (y, x0), tk in zip(chunk, tok):
                ys, xs = y // p, x0 // p
                acc[:, :, ys : ys + tile // p, xs : xs + tile // p] += tk.transpose(2, 3, 0, 1)
                cnt[ys : ys + tile // p, xs : xs + tile // p] += 1
            if progress:
                progress(min(1.0, (i + batch) / len(origins)))
        acc /= np.maximum(cnt, 1)[None, None]
        hh, ww = int(np.ceil(h / p)), int(np.ceil(w / p))
        return acc[:, :, :hh, :ww].astype("float16")
