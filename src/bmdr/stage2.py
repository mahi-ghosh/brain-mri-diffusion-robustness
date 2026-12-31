"""Stage 2: which models run in which part, how they are scored, and what is measured on healthy scans.

Follows docs/DECISIONS.md, entry 4. Lesion masks are used only in score_lesion_maps, and only to score.
"""
import shutil
import subprocess
import time
from itertools import combinations

import numpy as np
import pandas as pd
from scipy.ndimage import label

from .metrics import EIGHT_CONNECTED, flip, size_bin
from .stage1 import patient_interval

SIGNALS = ["recon_error", "q50", "q90", "q99", "q999", "maximum", "flagged_share", "mask_share"]


def mild_harsh_first(levels):
    """Levels are listed mild to harsh in the config. Run the two ends first, then the middle."""
    return list(levels) if len(levels) < 3 else [levels[0], levels[-1], *levels[1:-1]]


def substages(cfg):
    """{part: [(kind, level, damage_seed, sampling_seed), ...]}. Damaged models share the reference's sampling seed."""
    d, ref = cfg["damage"], cfg["seeds"]["inference"][0]
    if ref in cfg["stage2"]["undamaged_extra_seeds"]:
        raise ValueError("the extra undamaged runs must use new sampling seeds")
    return {"2a": [("none", 0, 0, s) for s in cfg["stage2"]["undamaged_extra_seeds"]],
            "2b": [("quantization", b, 0, ref) for b in mild_harsh_first(d["quantization_bits"])],
            "2c": [("pruning", p, 0, ref) for p in mild_harsh_first(d["pruning_percent"])],
            "2d": [("noise", f, s, ref) for s in cfg["seeds"]["damage"] for f in mild_harsh_first(d["noise_std_fraction"])]}


def extension_runs(extension, cfg):
    """The extra models of block 4, in the listed order. They share the reference's sampling seed, like every damaged model."""
    ref = cfg["seeds"]["inference"][0]
    runs = [(r["kind"], r["level"], r["damage_seed"], ref) for r in extension["runs"]]
    names, planned = [model_name(*r) for r in runs], {model_name(*r) for part in substages(cfg).values() for r in part}
    if len(set(names)) != len(names) or planned & set(names):
        raise ValueError("an extra model is listed twice or repeats a planned one")
    return runs


def model_name(kind, level, damage_seed, sampling_seed):
    if kind == "none":
        return f"undamaged_seed{sampling_seed}"
    return f"{kind}_{level}" + (f"_draw{damage_seed}" if kind == "noise" else "")


def output_status(maps, details, images, oval, limit):
    """'failed' = some output is not a number. 'collapsed' = the first rebuilt image no longer resembles the input."""
    if not all(np.isfinite(x).all() for x in (maps, *details.values())):
        return "failed", float("nan")
    x, y = np.asarray(images)[:, oval], details["x_rec_orig"][:, oval]
    x, y = x - x.mean(1, keepdims=True), y - y.mean(1, keepdims=True)
    size = np.sqrt((x ** 2).sum(1) * (y ** 2).sum(1))
    likeness = float(np.median(np.divide((x * y).sum(1), size, out=np.zeros(len(x)), where=size > 0)))
    return ("collapsed" if likeness < limit else "ok"), likeness


def healthy_signals(maps, details, images, ids, oval, undamaged_threshold):
    """One row per healthy scan, inside the brain oval. The threshold must be the UNDAMAGED model's (policy a)."""
    inside = maps[:, oval]
    q = np.quantile(inside, [0.5, 0.9, 0.99, 0.999], axis=1)
    return pd.DataFrame({
        "case": list(ids), "recon_error": np.abs(np.asarray(images) - details["x_rec_orig"])[:, oval].mean(1),
        "q50": q[0], "q90": q[1], "q99": q[2], "q999": q[3], "maximum": inside.max(1),
        "flagged_share": (inside > undamaged_threshold).mean(1), "mask_share": (details["mask"][:, oval] > 0).mean(1)})


def paired_difference(signals, reference):
    """This model minus the undamaged seed-0 model, on the same scan."""
    both = signals.merge(reference, on="case", suffixes=("", "_ref"), validate="one_to_one")
    if len(both) != len(signals):
        raise ValueError("the two models were not run on the same scans")
    return both[["case"]].assign(**{s: both[s] - both[s + "_ref"] for s in SIGNALS})


def score_lesion_maps(maps, masks, ids, thresholds, cfg, seed=0):
    """Score every lesion on its own map, at its mirror-image spot, and on other patients' maps (chance).

    thresholds: {key tuple: number}. Returns one row per lesion and threshold.
    `found_10` means at least 10% of the lesion is flagged, and so on for each configured overlap.
    """
    m, s, n = cfg["metrics"], cfg["stage2"], len(ids)
    shifts = np.random.default_rng(seed).permutation(np.arange(1, n))[:s["chance_partners"]]  # as in Stage 1
    rows = []
    for i, case in enumerate(ids):
        mask = np.asarray(masks[i], dtype=bool)
        labels, count = label(mask, structure=EIGHT_CONNECTED)
        for k in range(1, count + 1):
            r, c = np.nonzero(labels == k)
            mirror = mask.shape[1] - 1 - c  # left and right are the second axis
            own, other, chance = maps[i][r, c], maps[i][r, mirror], maps[(i + shifts) % n][:, r, c]
            info = {"case": case, "lesion": k, "size_px": len(r), "size_bin": size_bin(len(r), m["size_bin_edges"], m["size_bin_names"]),
                    "reachable": (own > 0).mean(), "mirror_usable": not mask[r, mirror].any()}
            for key, thr in thresholds.items():
                hits = {"found": (own > thr).sum(), "mirror": (other > thr).sum(), "chance": (chance > thr).sum(1)}
                row = {"key": key, **info, "overlap": hits["found"] / len(r)}
                for f in s["overlaps"]:
                    for what, hit in hits.items():
                        row[f"{what}_{round(f * 100)}"] = np.mean((hit > 0) & (hit >= f * len(r) - 1e-9))
                    row[f"found_{round(f * 100)}"] = bool(row[f"found_{round(f * 100)}"])
                rows.append(row)
    return pd.DataFrame(rows)


def summarise_lesions(lesions, reference, cfg):
    """One model and one threshold: rates by size, with patient-level intervals, against the undamaged seed-0 model."""
    both = lesions.merge(reference, on=["case", "lesion"], suffixes=("", "_ref"), validate="one_to_one")
    if len(both) != len(lesions):
        raise ValueError("the two models were not scored on the same lesions")
    out, boot = [], cfg["stage1"]["bootstrap"]
    for f in cfg["stage2"]["overlaps"]:
        p = round(f * 100)
        for name in ["all", *cfg["metrics"]["size_bin_names"]]:
            d = both if name == "all" else both[both["size_bin"] == name]
            if d.empty:
                continue
            found, before = d[f"found_{p}"].astype(float), d[f"found_{p}_ref"].astype(float)
            use = d[d["mirror_usable"].astype(bool)]
            row = {"overlap": f, "size": name, "lesions": len(d), "patients": d["case"].nunique()}
            for what, who, values in (("found", d["case"], found), ("minus_chance", d["case"], found - d[f"chance_{p}"]),
                                      ("minus_mirror", use["case"], use[f"found_{p}"].astype(float) - use[f"mirror_{p}"]),
                                      ("loss", d["case"], before - found)):
                if len(values):
                    row[what], row[what + "_low"], row[what + "_high"] = patient_interval(who, values, boot)
            flips = [flip(a, b) for a, b in zip(before, found)]
            out.append({**row, "chance": d[f"chance_{p}"].mean(), "mirror": use[f"mirror_{p}"].mean(),
                        "lost": flips.count("lost"), "gained": flips.count("gained")})
    return pd.DataFrame(out)


def noise_floor(runs, cfg):
    """Compare every pair of undamaged runs on the main result. runs: {name: that model's lesions table}.

    Returns the table of pairs and whether any pair disagrees "substantially" (docs/DECISIONS.md, entry 4, C2).
    """
    s, rows = cfg["stage2"], []
    column = f"found_{round(s['overlaps'][0] * 100)}"
    main = {n: d[(d["counting"] == "brain_oval") & (d["rule"] == "voxel_fpr")] for n, d in runs.items()}
    for policy in ("a_keep", "b_recalibrated"):
        for one, two in combinations(main, 2):
            x, y = (main[n][main[n]["policy"] == policy] for n in (one, two))
            both = x.merge(y, on=["case", "lesion"], suffixes=("_1", "_2"), validate="one_to_one")
            if both.empty or not len(x) == len(y) == len(both):
                raise ValueError("the undamaged runs were not scored on the same lesions")
            for name in ["all", *cfg["metrics"]["size_bin_names"]]:
                d = both if name == "all" else both[both["size_bin_1"] == name]
                if len(d):
                    a, b = d[column + "_1"].astype(bool), d[column + "_2"].astype(bool)
                    rows.append({"policy": policy, "run_1": one, "run_2": two, "size": name, "lesions": len(d),
                                 "found_1": a.mean(), "found_2": b.mean(), "difference": abs(a.mean() - b.mean()), "flips": (a != b).mean()})
    table = pd.DataFrame(rows)
    overall = table[table["size"] == "all"]
    too_far = (overall["difference"] > s["noise_floor_max_difference"] + 1e-9) | (overall["flips"] > s["noise_floor_max_flips"] + 1e-9)
    return table, bool(too_far.any())


def identical_runs(maps):
    """Pairs of runs whose anomaly maps match in every pixel. maps: {name: list of arrays}."""
    return [(a, b) for a, b in combinations(maps, 2) if all(np.array_equal(x, y) for x, y in zip(maps[a], maps[b], strict=True))]


def gpu_temperature():
    """Degrees C, or None if it cannot be read."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=20, check=True)
        return int(r.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


class Guard:
    """Called before each batch. Logs temperature and free space, warns if space is low, and waits while the GPU is too hot."""

    def __init__(self, cfg, folder, log, temperature=gpu_temperature, clock=time.monotonic, sleep=time.sleep, free=None):
        self.s, self.log, self.temperature, self.clock, self.sleep = cfg["stage2"], log, temperature, clock, sleep
        self.free = free or (lambda: shutil.disk_usage(folder).free / 1e9)
        self.hot_since, self.batches = None, 0

    def __call__(self):
        temp, free = self.temperature(), self.free()
        self.batches += 1
        self.log(f"  batch {self.batches}: GPU {'unknown' if temp is None else temp} C, {free:.0f} GB free")
        if free < self.s["min_free_gb"]:
            self.log(f"  WARNING: only {free:.1f} GB free")
        if temp is None or temp <= self.s["hot_c"]:
            self.hot_since = None
            return
        self.hot_since = self.clock() if self.hot_since is None else self.hot_since
        if self.clock() - self.hot_since >= 60 * self.s["hot_minutes"]:
            while temp is not None and temp > self.s["cool_c"]:
                self.log(f"  PAUSED: GPU at {temp} C")
                self.sleep(60)
                temp = self.temperature()
            self.hot_since = None
