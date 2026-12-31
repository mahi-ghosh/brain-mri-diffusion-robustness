"""Run the undamaged pretrained model on synthetic slices: shape, speed, memory, repeatability."""
import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT, load_config
from bmdr.model import anomaly_maps, load_model
from bmdr.synthetic import make_dataset

cfg = load_config()
model = load_model(cfg)
bs = cfg["model"]["batch_size"]
images, masks = make_dataset(bs, 0, lesion_radii=[None, 3, 7, 14])
torch.cuda.reset_peak_memory_stats()
runs = []
for _ in range(2):
    t = time.perf_counter()
    maps, d = anomaly_maps(model, images, seed=0, batch_size=bs, return_details=True)
    runs.append(maps)
    print(f"batch of {bs}: {time.perf_counter() - t:.1f} s")
print("map shape", maps.shape, "range", maps.min(), maps.max(), "all finite:", np.isfinite(maps).all())
print("largest difference between two same-seed runs:", np.abs(runs[0] - runs[1]).max())
print("mean map inside lesions", maps[masks].mean(), "| elsewhere", maps[~masks].mean())
print(f"peak VRAM {torch.cuda.max_memory_allocated() / 2**20:.0f} MiB")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(4, 5, figsize=(10, 8))
cols = [("input", images), ("first reconstruction", d["x_rec_orig"]), ("repaint mask", d["mask"]),
        ("final reconstruction", d["x_rec"]), ("anomaly map", maps)]
for i in range(4):
    for j, (name, a) in enumerate(cols):
        ax[i, j].imshow(a[i], cmap="magma" if j == 4 else "gray", vmin=0, vmax=0.4 if j == 4 else 1)
        ax[i, j].axis("off")
        ax[0, j].set_title(name, fontsize=9)
fig.tight_layout()
(REPO_ROOT / "results").mkdir(exist_ok=True)
fig.savefig(REPO_ROOT / "results" / "smoke_model.png", dpi=90)
