"""How alike are the prepared healthy slices and the ATLAS slices? Uses images only: no lesion masks, no model."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.atlas import SCALINGS, load_prepared  # noqa: E402
from bmdr.config import REPO_ROOT, load_config  # noqa: E402


def ovals(size, cfg):
    """The brain oval on the 128x128 grid, a slightly smaller one, and a head-sized one."""
    h, w = cfg["expected_shape"][1], cfg["expected_shape"][0]
    side, d = max(h, w), cfg["defacing"]
    pad_x, pad_y = (side - w) // 2, (side - h) // 2
    row, col = np.mgrid[:size, :size] * side / size + side / size / 2
    x, y = col - pad_x, h - 1 - (row - pad_y)
    r = np.sqrt(((x - d["brain_centre"][0]) / d["brain_radii"][0]) ** 2
                + ((y - d["brain_centre"][1]) / d["brain_radii"][1]) ** 2)
    return r <= 1, r <= 0.85, (r > 1.03) & (r <= 1.18), r > 1.5


def describe(images, cfg):
    brain, core, rim, air = ovals(images.shape[-1], cfg)
    rows = []
    for im in images:
        fine = im - ndimage.gaussian_filter(im, 1)
        rows.append({"brain brightness (median)": np.median(im[core]),
                     "brain contrast (p90-p10)": np.subtract(*np.percentile(im[core], [90, 10])),
                     "fine detail in brain": fine[core].std(),
                     "skull/scalp brightness (p90)": np.percentile(im[rim], 90),
                     "skull area cut off (share)": (im[rim] < 0.005).mean(),
                     "background noise": im[air].std(),
                     "very dark brain pixels (share)": (im[core] < 0.15).mean()})
    return pd.DataFrame(rows)


def main():
    cfg = load_config()
    tables = []
    for scaling in SCALINGS:
        groups = {}
        for name in ("atlas", "dlbs"):
            folder = REPO_ROOT / cfg[name]["prepared_dir"]
            images, ids, _ = load_prepared(folder, with_masks=False, scaling=scaling)
            if name == "dlbs":
                age = pd.read_csv(folder / "scans.csv").set_index("scan")["age"]
                images = images[(age.loc[ids] >= cfg["dlbs"]["min_age"]).to_numpy()]
            groups[name] = describe(images, cfg["atlas"])
        a, d = groups["atlas"], groups["dlbs"]
        out = pd.DataFrame({"ATLAS median": a.median(), "ATLAS 5%": a.quantile(.05), "ATLAS 95%": a.quantile(.95),
                            "healthy median": d.median(), "healthy 5%": d.quantile(.05), "healthy 95%": d.quantile(.95)})
        # 0.5 = the two groups cannot be told apart on this measure; 0 or 1 = completely different
        ranks = pd.concat([a, d]).rank().to_numpy()[len(a):]
        out["separation"] = (ranks.sum(0) - len(d) * (len(d) + 1) / 2) / (len(a) * len(d))
        print(f"\nscaling by {scaling}: {len(a)} ATLAS slices, {len(d)} healthy slices\n{out.round(3).to_string()}")
        tables.append(out.rename_axis("measure").reset_index().assign(scaling=scaling))
    pd.concat(tables).to_csv(REPO_ROOT / cfg["dlbs"]["prepared_dir"] / "match_with_atlas.csv", index=False)


if __name__ == "__main__":
    main()
