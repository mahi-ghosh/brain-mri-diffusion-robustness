"""Extra checks on the Stage 1 results, added AFTER seeing them. Needs stage1/ from run_stage1.py; about 1 minute.

Mirror check: is the matching spot on the other side of the same brain flagged as often as the lesion?
Unlike the planned chance check, this also allows for a scan that is noisy all over.
"""
import argparse
import json
import warnings

import numpy as np
import pandas as pd
from scipy.ndimage import label
from run_stage1 import load_cohorts

from bmdr.atlas import model_brain_oval
from bmdr.config import REPO_ROOT, add_results_option, load_config
from bmdr.metrics import EIGHT_CONNECTED, size_bin
from bmdr.model import anomaly_maps, load_model
from bmdr.stage1 import patient_interval


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_results_option(parser)
    out = parser.parse_args().results / "stage1"
    warnings.filterwarnings("ignore", category=FutureWarning)
    cfg = load_config()
    m, n_boot, model = cfg["metrics"], cfg["stage1"]["bootstrap"], load_model(cfg)
    oval = model_brain_oval(cfg["atlas"], cfg["model"]["image_size"])
    internal = json.loads((out / "internal_thresholds.json").read_text())
    scans = pd.read_csv(REPO_ROOT / cfg["atlas"]["prepared_dir"] / "scans.csv").set_index("scan")
    patchy = set(scans.index[scans["blank_in_brain_mm2"] > 0])  # small blank patches, under the exclusion limit
    for scaling, chosen in internal.items():
        *_, lesion = load_cohorts(cfg, scaling)
        model.masking_threshold = chosen["threshold"]
        maps = anomaly_maps(model, lesion.images, cfg["seeds"]["inference"][0], cfg["model"]["batch_size"],
                            cache_dir=out / "cache" / scaling)
        t = pd.read_csv(out / scaling / "thresholds.csv")
        limit = t[(t["policy"] == "keep_baseline") & (t["counting"] == "brain_oval") & (t["rule"] == "voxel_fpr")]["threshold"].item()
        rows, on_lesion, flagged_total = [], 0, 0
        for case, amap, mask in zip(lesion.ids, maps, np.asarray(lesion.masks, dtype=bool)):
            flagged = amap > limit
            on_lesion, flagged_total = on_lesion + (flagged & mask & oval).sum(), flagged_total + (flagged & oval).sum()
            labels, n = label(mask, structure=EIGHT_CONNECTED)
            for k in range(1, n + 1):
                here = labels == k
                mirror = here[:, ::-1]  # left and right are the second axis; the template is symmetric
                rows.append({"case": case, "size": size_bin(int(here.sum()), m["size_bin_edges"], m["size_bin_names"]),
                             "share": flagged[here].mean(), "mirror_share": flagged[mirror].mean(),
                             "usable": not (mirror & mask).any()})  # skip if the mirror spot is also lesion
        d = pd.DataFrame(rows)
        d["found"] = d["share"] >= m["min_overlap_fraction"] - 1e-9
        d["mirror"] = d["mirror_share"] >= m["min_overlap_fraction"] - 1e-9
        print(f"\n{scaling}: threshold {limit:.4f}; patients with a found lesion {d.groupby('case')['found'].any().mean():.3f}; "
              f"flagged oval pixels that lie on a lesion {on_lesion / flagged_total:.3f}; "
              f"found without {d['case'][d['case'].isin(patchy)].nunique()} patchy scans {d[~d['case'].isin(patchy)]['found'].mean():.3f}")
        for name in ["all", *m["size_bin_names"]]:
            q = d if name == "all" else d[d["size"] == name]
            u = q[q["usable"]]
            gain, low, high = patient_interval(u["case"], u["found"].astype(float) - u["mirror"], n_boot)
            print(f"  {name:6} found {q['found'].mean():.3f}; needing 25% / 50% overlap {(q['share'] >= .25).mean():.3f} / "
                  f"{(q['share'] >= .5).mean():.3f}; {len(u)} usable: found {u['found'].mean():.3f}, mirror {u['mirror'].mean():.3f}, "
                  f"difference {gain:.3f} [{low:.3f}, {high:.3f}]")


if __name__ == "__main__":
    main()
