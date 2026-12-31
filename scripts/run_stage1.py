"""Stage 1: run the UNDAMAGED model on the real scans, with both brightness scalings. Follows docs/DECISIONS.md, entry 3.

Takes about 3.5 hours. Every batch is saved, so it can be stopped and started again.
Writes to stage1/ in the results folder (default results/rerun/, ignored by git). Finished results are not made again: remove them first.
"""
import argparse
import copy
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.atlas import load_prepared, model_brain_oval  # noqa: E402
from bmdr.config import REPO_ROOT, RESULTS, add_results_option, load_config  # noqa: E402
from bmdr.experiment import Cohort, run  # noqa: E402
from bmdr.model import anomaly_maps, load_model  # noqa: E402
from bmdr.record import remove_marker, scans_code, settings_code, sha256, stage1_finished, write_manifest, write_marker  # noqa: E402
from bmdr.splits import check_not_trained_on, split_healthy  # noqa: E402
from bmdr.stage1 import chance_detection, lesion_summary  # noqa: E402
from bmdr.thresholds import voxel_fpr_threshold  # noqa: E402

OUT = RESULTS / "stage1"
KEYS = ["scaling", "counting", "rule"]


def load_cohorts(cfg, scaling):
    s = cfg["stage1"]
    images, ids, _ = load_prepared(REPO_ROOT / cfg["dlbs"]["prepared_dir"], False, scaling)
    ages = pd.read_csv(REPO_ROOT / cfg["dlbs"]["prepared_dir"] / "scans.csv").set_index("scan")["age"]
    where = {p: i for i, p in enumerate(ids)}
    old = [p for p in ids if ages[p] >= cfg["dlbs"]["min_age"]]
    groups = split_healthy(old, [s["n_reset_internal"], s["n_calibration"], s["n_healthy_test"]], s["split_seed"])
    healthy = [Cohort(images[[where[p] for p in g]], g) for g in groups]
    images, ids, masks = load_prepared(REPO_ROOT / cfg["atlas"]["prepared_dir"], True, scaling)
    seen = masks.any(axis=(1, 2))
    lesion = Cohort(images[seen], [p for p, keep in zip(ids, seen) if keep], masks[seen])
    for c in (*healthy, lesion):
        check_not_trained_on(c.ids)
    return *healthy, lesion


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_results_option(parser)
    results, cfg = parser.parse_args().results, load_config()
    OUT = results / "stage1"
    if stage1_finished(results):
        raise SystemExit(f"Stage 1 results already exist in {OUT}, so nothing was run.\nTo rerun, remove or rename that folder, then start again.\n"
                         f"Stage 2 is made from these results, so remove {results / 'stage2'} as well.")
    remove_marker(OUT, "internal_thresholds.json")
    settings, scans = settings_code(cfg), {}
    cfg["damage"].update(quantization_bits=[], pruning_percent=[], noise_std_fraction=[])  # undamaged model only
    seed, batch = cfg["seeds"]["inference"][0], cfg["model"]["batch_size"]
    model, internal, summaries, false_alarms = load_model(cfg), {}, [], []
    published = model.masking_threshold
    oval = model_brain_oval(cfg["atlas"], cfg["model"]["image_size"])
    for scaling in (cfg["atlas"]["main_scaling"], cfg["atlas"]["comparison_scaling"]):
        start, cache = time.time(), OUT / "cache" / scaling
        reset, calibration, healthy_test, lesion = load_cohorts(cfg, scaling)
        scans[scaling] = scans_code((reset, calibration, healthy_test, lesion))

        # Step 1: reset the internal threshold. The first-pass score it is compared with does not depend on it.
        model.masking_threshold = published
        _, details = anomaly_maps(model, reset.images, seed, batch, True, cache)
        first_pass = details["x_res_orig"]
        inside = np.broadcast_to(oval, first_pass.shape)
        internal[scaling] = {"threshold": voxel_fpr_threshold(first_pass, inside, cfg["stage1"]["internal_fpr"]),
                             "healthy_share_above_published": float((first_pass[inside] > published).mean())}
        print(f"{scaling}: internal threshold {internal[scaling]}, {time.time() - start:.0f} s", flush=True)
        model.masking_threshold = internal[scaling]["threshold"]

        # Step 2: detection thresholds, false alarms and lesions, with the same code Stage 2 will use.
        run_cfg = copy.deepcopy(cfg)
        run_cfg["model"]["masking_threshold"] = model.masking_threshold
        tables = run(run_cfg, model, calibration, healthy_test, lesion, OUT / scaling,
                     log=lambda x: print(x, flush=True), cache_dir=cache)

        # Step 3: summaries. The maps come back from the saved files.
        maps = anomaly_maps(model, lesion.images, seed, batch, cache_dir=cache)
        keep = {k: v[v["policy"] == "keep_baseline"] for k, v in tables.items()}  # both policies are identical here
        for t in keep["thresholds"].itertuples():
            pick = lambda d: d[(d["counting"] == t.counting) & (d["rule"] == t.rule)]  # noqa: E731
            tag = dict(zip(KEYS, (scaling, t.counting, t.rule)))
            chance = chance_detection(maps, lesion.masks, lesion.ids, t.threshold, cfg)
            rows = pick(keep["lesions"]).merge(chance, on=["case", "lesion"], validate="one_to_one")
            summaries.append(lesion_summary(rows, cfg).assign(**tag))
            for name, g in pick(keep["slices"]).groupby("cohort"):
                false_alarms.append({**tag, "threshold": t.threshold, "cohort": name, "slices": len(g),
                                     "pixels_flagged": g["false_px"].sum() / g["healthy_px"].sum(),
                                     "slices_with_any_flag": g["any_flag"].mean(), "blobs_per_slice": g["false_blobs"].mean()})
        print(f"{scaling}: finished, {time.time() - start:.0f} s", flush=True)
    summary = pd.concat(summaries)
    summary = summary[KEYS + [c for c in summary if c not in KEYS]]
    summary.to_csv(OUT / "lesions_summary.csv", index=False)
    pd.DataFrame(false_alarms).to_csv(OUT / "false_alarms.csv", index=False)
    write_manifest(OUT, {"settings": settings, "weights": sha256(REPO_ROOT / cfg["model"]["weights"]), "scans": scans,
                         "internal_thresholds": {k: v["threshold"] for k, v in internal.items()}})
    write_marker(OUT, "internal_thresholds.json", internal)  # last: it marks Stage 1 as finished
    print(summary.round(3).to_string(index=False))
    print(pd.DataFrame(false_alarms).round(4).to_string(index=False))


if __name__ == "__main__":
    main()
