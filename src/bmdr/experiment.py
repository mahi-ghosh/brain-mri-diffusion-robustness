"""Run every damaged model under both threshold policies and save raw results as CSV files."""
import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from .damage import apply_damage, damage_plan
from .metrics import flip, score_lesions, score_slice
from .model import anomaly_maps
from .thresholds import calibrate, counted_pixels


@dataclass
class Cohort:
    """A group of slices. masks is None for healthy scans."""
    images: np.ndarray
    ids: list
    masks: np.ndarray | None = None


def _score(maps, cohort, name, threshold, counted, cfg):
    """counted limits the false alarms only. Lesions are always scored in full."""
    m = cfg["metrics"]
    slices, lesions = [], []
    for i, case in enumerate(cohort.ids):
        flagged = maps[i] > threshold
        mask = None if cohort.masks is None else cohort.masks[i]
        slices.append({"cohort": name, "case": case, **score_slice(flagged, counted[i], mask)})
        if mask is not None:
            args = (mask, m["min_overlap_fraction"], m["size_bin_edges"], m["size_bin_names"])
            # AutoDDPM's map is exactly 0 outside its internal repaint mask, so no threshold can flag
            # those pixels. "reachable" is the largest share of the lesion that ANY threshold could flag.
            reachable = score_lesions(maps[i] > 0, *args)
            lesions += [{"case": case, **r, "reachable": best["overlap"]}
                        for r, best in zip(score_lesions(flagged, *args), reachable)]
    return slices, lesions


def run(cfg, model, calibration: Cohort, healthy_test: Cohort, lesion: Cohort, out_dir, log=print, cache_dir=None):
    if calibration.masks is not None:
        raise ValueError("calibration scans must be healthy scans without lesion masks")
    if set(calibration.ids) & (set(healthy_test.ids) | set(lesion.ids)):
        raise ValueError("a scan is used both to set thresholds and to test them")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")

    original = {k: v.detach().clone() for k, v in model.unet.state_dict().items()}
    cache = {"cache_dir": cache_dir} if cache_dir else {}  # lets a long run be stopped and continued
    cohorts = {"calibration": calibration, "healthy_test": healthy_test, "lesion": lesion}
    counted = {n: counted_pixels(c.images, cfg) for n, c in cohorts.items()}
    tables = {"slices": [], "lesions": [], "thresholds": []}
    try:
        for inf_seed in cfg["seeds"]["inference"]:
            baseline_thresholds, baseline = None, {}
            for kind, level, dmg_seed in damage_plan(cfg):
                start = time.perf_counter()
                model.unet.load_state_dict(
                    apply_damage(original, kind, level, dmg_seed, cfg["damage"]["min_ndim"]), strict=True)
                maps = {n: anomaly_maps(model, c.images, inf_seed, cfg["model"]["batch_size"], **cache)
                        for n, c in cohorts.items()}
                own = calibrate(maps["calibration"], calibration.images, cfg)
                if min(own.values()) <= 0:
                    log("WARNING: a threshold is 0, so every pixel AutoDDPM repainted counts as flagged")
                baseline_thresholds = baseline_thresholds or own  # the undamaged model always runs first
                for policy, chosen in (("keep_baseline", baseline_thresholds), ("recalibrated", own)):
                    for (counting, rule), thr in chosen.items():
                        tag = {"damage": kind, "level": level, "damage_seed": dmg_seed,
                               "inference_seed": inf_seed, "policy": policy, "counting": counting, "rule": rule}
                        tables["thresholds"].append({**tag, "threshold": thr})
                        for name in ("healthy_test", "lesion"):
                            s_rows, l_rows = _score(maps[name], cohorts[name], name, thr, counted[name][counting], cfg)
                            for table, rows, field in (("slices", s_rows, "any_flag"), ("lesions", l_rows, "detected")):
                                for r in rows:
                                    key = (table, policy, counting, rule, name, r["case"], r.get("lesion"))
                                    if kind == "none":
                                        baseline[key] = r[field]
                                    tables[table].append({**tag, **r, "flip": flip(baseline[key], r[field])})
                for t, rows in tables.items():  # save after every model, so a crash loses little
                    pd.DataFrame(rows).to_csv(out / f"{t}.csv", index=False)
                log(f"{kind} {level} (seed {inf_seed}): {time.perf_counter() - start:.0f} s "
                    + json.dumps({" ".join(k): round(v, 4) for k, v in own.items()}))
    finally:
        model.unet.load_state_dict(original)  # always hand back an undamaged model
    return {t: pd.DataFrame(rows) for t, rows in tables.items()}
