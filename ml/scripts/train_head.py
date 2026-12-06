"""Train water-segmentation heads on frozen OlmoEarth Sentinel-1 embeddings (Sen1Floods11 hand labels).

    python scripts/train_head.py --head embunet --epochs 40
    python scripts/train_head.py --head linear  --epochs 20

Evaluates on the official valid / test / Bolivia (held-out country) splits and compares with a
per-chip Otsu threshold on VV backscatter, the classic SAR flood-mapping baseline.
Writes checkpoints/<head>_s1.pt and checkpoints/<head>_s1_metrics.json.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import rasterio
import torch
import torch.nn.functional as F
from skimage.filters import threshold_otsu

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from floodml.config import settings  # noqa: E402
from floodml.embed import pick_device  # noqa: E402
from floodml.model import build_head, sar_features, save_head  # noqa: E402

ROOT = settings.data_dir / "sen1floods11"


def read_split(name: str) -> list[str]:
    with open(ROOT / "splits" / f"flood_{name}_data.csv") as fh:
        return [row[0].replace("_S1Hand.tif", "") for row in csv.reader(fh) if row]


def load_chip(cid: str, emb_dir: Path) -> dict:
    with rasterio.open(ROOT / "S1Hand" / f"{cid}_S1Hand.tif") as ds:
        s1 = ds.read().astype("float32")
    with rasterio.open(ROOT / "LabelHand" / f"{cid}_LabelHand.tif") as ds:
        lab = ds.read(1).astype("int8")
    nod = ~np.isfinite(s1).all(0)
    s1 = np.nan_to_num(s1, nan=-25.0)
    lab[nod] = -1
    emb = np.load(emb_dir / f"{cid}.npy")  # [D, H/4, W/4] float16
    return {"id": cid, "s1": s1.astype("float16"), "lab": lab, "emb": emb}


class Metrics:
    def __init__(self) -> None:
        self.tp = self.fp = self.fn = self.tn = 0

    def update(self, pred: np.ndarray, lab: np.ndarray) -> None:
        v = lab >= 0
        p, t = pred[v].astype(bool), lab[v].astype(bool)
        self.tp += int((p & t).sum())
        self.fp += int((p & ~t).sum())
        self.fn += int((~p & t).sum())
        self.tn += int((~p & ~t).sum())

    def result(self) -> dict:
        iou = self.tp / max(1, self.tp + self.fp + self.fn)
        prec = self.tp / max(1, self.tp + self.fp)
        rec = self.tp / max(1, self.tp + self.fn)
        f1 = 2 * prec * rec / max(1e-9, prec + rec)
        acc = (self.tp + self.tn) / max(1, self.tp + self.tn + self.fp + self.fn)
        return {"iou": round(iou, 4), "f1": round(f1, 4), "precision": round(prec, 4),
                "recall": round(rec, 4), "accuracy": round(acc, 4)}


def otsu_pred(s1: np.ndarray) -> np.ndarray:
    vv = s1[0].astype("float32")
    try:
        t = threshold_otsu(vv[(vv > -40) & (vv < 5)])
    except ValueError:
        t = -15.0
    t = min(t, -12.0)  # keep Otsu from splitting land/land on chips without water
    return vv < t


def batch_tensors(items, crop: int | None, device, train: bool):
    embs, sars, labs = [], [], []
    for it in items:
        emb, s1, lab = it["emb"], it["s1"], it["lab"]
        if crop:
            H = s1.shape[1]
            y = random.randrange(0, (H - crop) // 4 + 1) * 4
            x = random.randrange(0, (H - crop) // 4 + 1) * 4
            s1 = s1[:, y : y + crop, x : x + crop]
            lab = lab[y : y + crop, x : x + crop]
            emb = emb[:, y // 4 : (y + crop) // 4, x // 4 : (x + crop) // 4]
        e, s, l_ = torch.from_numpy(emb.astype("float32")), torch.from_numpy(s1.astype("float32")), torch.from_numpy(lab)
        if train:
            if random.random() < 0.5:
                e, s, l_ = e.flip(-1), s.flip(-1), l_.flip(-1)
            if random.random() < 0.5:
                e, s, l_ = e.flip(-2), s.flip(-2), l_.flip(-2)
            k = random.randrange(4)
            e, s, l_ = torch.rot90(e, k, (-2, -1)), torch.rot90(s, k, (-2, -1)), torch.rot90(l_, k, (-2, -1))
        embs.append(e), sars.append(s), labs.append(l_)
    e = torch.stack(embs).to(device)
    s = torch.stack(sars).to(device)
    return e, sar_features(s[:, 0], s[:, 1]), torch.stack(labs).to(device)


def loss_fn(logits: torch.Tensor, lab: torch.Tensor, pos_weight: float) -> torch.Tensor:
    valid = lab >= 0
    target = (lab == 1).float()
    lg = logits[:, 0]
    bce = F.binary_cross_entropy_with_logits(
        lg[valid], target[valid], pos_weight=torch.tensor(pos_weight, device=lg.device)
    )
    p = torch.sigmoid(lg) * valid
    inter = (p * target * valid).sum()
    dice = 1 - (2 * inter + 1) / (p.sum() + (target * valid).sum() + 1)
    return bce + dice


@torch.no_grad()
def evaluate(model, chips, device, thr=0.5) -> dict:
    model.eval()
    m, mo = Metrics(), Metrics()
    for it in chips:
        e, s, lab = batch_tensors([it], None, device, False)
        prob = torch.sigmoid(model(e, s))[0, 0].cpu().numpy()
        m.update(prob > thr, it["lab"])
        mo.update(otsu_pred(it["s1"]), it["lab"])
    return {"model": m.result(), "otsu_vv": mo.result()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--head", default="embunet", choices=["embunet", "linear"])
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--crop", type=int, default=256)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--emb-dir", default=None)
    ap.add_argument("--device", default=None)
    args = ap.parse_args()
    random.seed(0), np.random.seed(0), torch.manual_seed(0)

    emb_dir = Path(args.emb_dir) if args.emb_dir else ROOT / f"emb_{settings.olmoearth_model.lower()}_p{settings.patch_size}"
    device = pick_device(args.device)
    splits = {k: [load_chip(c, emb_dir) for c in read_split(k)] for k in ("train", "valid", "test", "bolivia")}
    train = splits["train"]
    emb_dim = train[0]["emb"].shape[0]
    pos = sum(int((c["lab"] == 1).sum()) for c in train)
    neg = sum(int((c["lab"] == 0).sum()) for c in train)
    pos_weight = float(np.clip(neg / max(pos, 1), 1, 10))
    print(f"device={device} emb_dim={emb_dim} train={len(train)} pos_weight={pos_weight:.2f}", flush=True)

    model = build_head(args.head, emb_dim).to(device)
    n_params = sum(p.numel() for p in model.parameters())
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    steps_per_epoch = max(1, (len(train) * 2) // args.batch)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, args.lr, total_steps=args.epochs * steps_per_epoch)

    best, best_state, t0 = -1.0, None, time.time()
    for ep in range(args.epochs):
        model.train()
        tot = 0.0
        for _ in range(steps_per_epoch):
            e, s, lab = batch_tensors(random.sample(train, args.batch), args.crop, device, True)
            loss = loss_fn(model(e, s), lab, pos_weight)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            tot += loss.item()
        val = evaluate(model, splits["valid"], device)["model"]
        if val["iou"] > best:
            best, best_state = val["iou"], {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        print(f"ep {ep + 1:3d} loss {tot / steps_per_epoch:.4f} val IoU {val['iou']:.4f} best {best:.4f} "
              f"({time.time() - t0:.0f}s)", flush=True)

    model.load_state_dict(best_state)
    results = {k: evaluate(model, splits[k], device) for k in ("valid", "test", "bolivia")}
    meta = {
        "emb_dim": emb_dim, "sar_ch": 2, "encoder": settings.olmoearth_model, "patch_size": settings.patch_size,
        "head": args.head, "params": n_params, "epochs": args.epochs, "trained_on": "Sen1Floods11 HandLabeled (train split)",
        "results": results,
    }
    out = settings.head_checkpoint.parent
    out.mkdir(parents=True, exist_ok=True)
    save_head(out / f"{args.head}_s1.pt", model, args.head, meta)
    (out / f"{args.head}_s1_metrics.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
