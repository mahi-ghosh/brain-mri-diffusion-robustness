"""Full rehearsal on fake slices: every damage level, both policies, CSV output.

Uses the short diffusion schedule from the config's `synthetic` section. It proves the code works;
its detection numbers mean nothing about real MRI.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT, load_config
from bmdr.experiment import Cohort, run
from bmdr.model import load_model
from bmdr.synthetic import make_dataset

cfg = load_config()
s = cfg["synthetic"]
cfg["model"].update(s["short_schedule"])


def cohort(prefix, n, seed, radii=None):
    images, masks = make_dataset(n, seed, cfg["model"]["image_size"], radii)
    return Cohort(images, [f"{prefix}{i}" for i in range(n)], masks if radii else None)


tables = run(cfg, load_model(cfg), cohort("cal", s["n_calibration"], s["seed"]),
             cohort("healthy", s["n_healthy_test"], s["seed"] + 1),
             cohort("lesion", s["n_lesion"], s["seed"] + 2, s["lesion_radii"]),
             REPO_ROOT / "results" / "synthetic", log=lambda x: print(x, flush=True))
keys = ["damage", "level", "policy", "counting", "rule"]
summary = tables["lesions"].groupby(keys, sort=False).agg(
    detected=("detected", "mean"), lost=("flip", lambda f: (f == "lost").sum()), gained=("flip", lambda f: (f == "gained").sum()))
healthy = tables["slices"].query("cohort == 'healthy_test'").groupby(keys, sort=False)
summary["healthy_slices_flagged"] = healthy["any_flag"].mean()
summary["healthy_px_flagged"] = healthy["false_px"].sum() / healthy["healthy_px"].sum()
print(summary.round(3).to_string())
