"""Ask the model to invent images from pure noise. This shows what its training images looked like
(for example: skull or no skull, orientation), which tells us how to prepare new data."""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT, load_config
from bmdr.model import load_model

model = load_model(load_config())
torch.manual_seed(0)
with torch.autocast("cuda"):  # lower precision is fine for a picture, and faster
    x = model.sample(torch.randn(4, 1, 128, 128, device="cuda"), noise_level=999, verbose=False)
fig, ax = plt.subplots(1, 4, figsize=(12, 3.2))
for a, im in zip(ax, x[:, 0].float().clamp(0, 1).cpu()):
    a.imshow(im, cmap="gray", vmin=0, vmax=1)
    a.axis("off")
fig.tight_layout()
(REPO_ROOT / "results").mkdir(exist_ok=True)
fig.savefig(REPO_ROOT / "results" / "samples_from_noise.png", dpi=80)
