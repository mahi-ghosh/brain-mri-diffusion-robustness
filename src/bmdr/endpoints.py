"""The three primary endpoints of Stage 2 and their noise floor, exactly as fixed in docs/DECISIONS.md, entry 5.

E1 change in lesions found, E2 change in healthy false alarms, E3 decision flips (lost and gained lesions, separately).
All use the main result: brain-oval counting, the 1% pixel rule and 10% overlap. Changes are damaged minus undamaged.
"""
from itertools import combinations, permutations

import numpy as np
import pandas as pd

from bmdr.stage1 import patient_interval

POLICIES = ("a_keep", "b_recalibrated")


def main_rows(table, policy):
    return table[(table["counting"] == "brain_oval") & (table["rule"] == "voxel_fpr") & (table["policy"] == policy)]


def paired_found(first, second, policy, size="all"):
    """One row per lesion: was it found in the first run, and in the second?"""
    keep = ["case", "lesion", "size_bin", "found_10"]
    x, y = main_rows(first, policy)[keep], main_rows(second, policy)[keep]
    both = x.merge(y, on=["case", "lesion", "size_bin"], suffixes=("_1", "_2"), validate="one_to_one")
    if both.empty or not len(both) == len(x) == len(y):
        raise ValueError("the two runs were not scored on the same lesions")
    both = both if size == "all" else both[both["size_bin"] == size]
    return both["case"], both["found_10_1"].astype(bool), both["found_10_2"].astype(bool)


def paired_false_alarms(first, second):
    """One row per reserved healthy scan: flagged share of the oval in each run, policy (a)."""
    x, y = (main_rows(t, "a_keep").query("cohort == 'healthy_test'")[["case", "false_px", "healthy_px"]] for t in (first, second))
    both = x.merge(y, on=["case", "healthy_px"], suffixes=("_1", "_2"), validate="one_to_one")
    if both.empty or not len(both) == len(x) == len(y):
        raise ValueError("the two runs were not scored on the same healthy scans")
    if both["healthy_px"].nunique() != 1:
        raise ValueError("pooling by a plain average needs the same oval in every scan")
    return both["case"], both["false_px_1"] / both["healthy_px"], both["false_px_2"] / both["healthy_px"]


def floor(lesions, slices, sizes):
    """Noise floor from the undamaged runs. lesions, slices: {run name: table}. Returns one row per endpoint, policy and size."""
    rows = [{"endpoint": "E2", "policy": "a_keep", "size": "all", "floor": max(
        abs(b.mean() - a.mean()) for _, a, b in (paired_false_alarms(slices[p], slices[q]) for p, q in combinations(slices, 2)))}]
    for policy in POLICIES:
        for size in ("all", *sizes):
            pairs = [paired_found(lesions[p], lesions[q], policy, size)[1:] for p, q in permutations(lesions, 2)]
            rows.append({"endpoint": "E1", "policy": policy, "size": size, "floor": max(abs(b.mean() - a.mean()) for a, b in pairs)})
            rows.append({"endpoint": "E3", "policy": policy, "size": size, "floor": max((a & ~b).mean() for a, b in pairs)})
    return pd.DataFrame(rows)


def endpoints(lesions, slices, reference_lesions, reference_slices, floors, sizes, n_boot):
    """All endpoints for one damaged model. `beyond` follows the written rule for each endpoint."""
    limit = floors.set_index(["endpoint", "policy", "size"])["floor"]
    rows = []

    def add(endpoint, policy, size, what, cases, values):
        change, low, high = patient_interval(cases, values, n_boot)
        at = limit[endpoint, policy, size]
        beyond = abs(change) > at + 1e-12 and (endpoint == "E3" or low > 0 or high < 0)
        rows.append({"endpoint": endpoint, "policy": policy, "size": size, "what": what, "value": change, "low": low, "high": high,
                     "floor": at, "beyond": bool(beyond)})

    case, before, after = paired_false_alarms(reference_slices, slices)
    add("E2", "a_keep", "all", "change in healthy pixels flagged", case, after - before)
    for policy in POLICIES:
        for size in ("all", *sizes):
            case, before, after = paired_found(reference_lesions, lesions, policy, size)
            add("E1", policy, size, "change in lesions found", case, after.astype(float) - before.astype(float))
            add("E3", policy, size, "lost", case, before & ~after)
            add("E3", policy, size, "gained", case, ~before & after)
    return pd.DataFrame(rows)
