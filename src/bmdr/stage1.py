"""Stage 1 summaries: how many lesions the undamaged model finds, how sure we are, and a chance check.

Nothing here sets a threshold. Lesion masks are used only to score.
"""
import numpy as np
import pandas as pd

from .metrics import score_lesions


def chance_detection(maps, masks, ids, threshold, cfg, partners=20, seed=0):
    """Score every lesion on the maps of OTHER patients: the detection rate you get without seeing the lesion.

    Returns one row per lesion with `chance`, the share of partner maps that "detect" it.
    """
    m, n = cfg["metrics"], len(ids)
    if n < 2:
        raise ValueError("need at least two patients")
    shifts = np.random.default_rng(seed).permutation(np.arange(1, n))[:partners]  # never 0, so never the same patient
    rows = []
    for i, case in enumerate(ids):
        hits = [[r["detected"] for r in score_lesions(maps[(i + s) % n] > threshold, masks[i], m["min_overlap_fraction"],
                                                      m["size_bin_edges"], m["size_bin_names"])] for s in shifts]
        rows += [{"case": case, "lesion": k + 1, "chance": c} for k, c in enumerate(np.mean(hits, axis=0))]
    return pd.DataFrame(rows)


def patient_interval(cases, values, n_boot, seed=0):
    """Mean of values and its 95% interval, resampling whole patients (their lesions are not independent)."""
    per = pd.DataFrame({"case": list(cases), "v": np.asarray(values, dtype=float)}).groupby("case")["v"].agg(["sum", "count"])
    picks = np.random.default_rng(seed).integers(0, len(per), (n_boot, len(per)))
    boot = per["sum"].to_numpy()[picks].sum(1) / per["count"].to_numpy()[picks].sum(1)
    return per["sum"].sum() / per["count"].sum(), *np.percentile(boot, [2.5, 97.5])


def lesion_summary(lesions, cfg):
    """lesions: one threshold's rows, with `detected`, `chance` and `reachable`. One line for all, then per size group."""
    s, out = cfg["stage1"], []
    for name in ["all", *cfg["metrics"]["size_bin_names"]]:
        part = lesions if name == "all" else lesions[lesions["size_bin"] == name]
        if part.empty:
            continue
        rate, lo, hi = patient_interval(part["case"], part["detected"], s["bootstrap"])
        gain, g_lo, g_hi = patient_interval(part["case"], part["detected"].astype(float) - part["chance"], s["bootstrap"])
        out.append({"size": name, "lesions": len(part), "patients": part["case"].nunique(), "detected": rate,
                    "low": lo, "high": hi, "chance": part["chance"].mean(), "gain": gain, "gain_low": g_lo, "gain_high": g_hi,
                    "reachable": (part["reachable"] >= cfg["metrics"]["min_overlap_fraction"]).mean(),
                    "too_few": bool(rate < s["floor_sensitivity"] or g_lo <= 0)})
    return pd.DataFrame(out)
