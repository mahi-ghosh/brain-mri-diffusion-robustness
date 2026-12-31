"""Make sure no scan used to calibrate or test was also used to train AutoDDPM."""
import re

import numpy as np

from .model import THIRD_PARTY

# IXI, fastMRI, ATLAS (sub-r001s002) and DLBS (sub-123)
_ID = re.compile(r"(IXI\d+|file_brain_[A-Za-z0-9]+_\d+_\d+|sub-r\d+s\d+|sub-\d+)")


def scan_id(name):
    found = _ID.search(str(name))
    if not found:
        raise ValueError(f"no known scan ID in: {name}")
    return found.group(1)


def read_ids(*relative_paths):
    ids = set()
    for p in relative_paths:
        lines = (THIRD_PARTY / "data" / p).read_text().split()
        ids |= {scan_id(line) for line in lines if line != "filename"}
    return ids


def training_ids():
    """Every scan in either published training list (the lists differ by one fastMRI scan)."""
    return read_ids("CAPS_IXI/splits/ixi_normal_train.csv", "fastMRI/normal_train.csv")


def published_heldout_ids():
    return {"val": read_ids("fastMRI/normal_val.csv"), "test": read_ids("fastMRI/normal_test.csv")}


def check_not_trained_on(names):
    leaked = sorted({scan_id(n) for n in names} & training_ids())
    if leaked:
        raise ValueError(f"{len(leaked)} scan(s) were used to train the model, e.g. {leaked[:3]}")


def split_healthy(ids, sizes, seed):
    """Shuffle the people once with a fixed seed and cut the list into groups that never overlap."""
    ids = sorted(ids)
    if len(set(ids)) != len(ids) or sum(sizes) > len(ids):
        raise ValueError(f"repeated IDs, or not enough healthy scans for this split: {len(ids)} found, {sum(sizes)} needed")
    order = [ids[i] for i in np.random.default_rng(seed).permutation(len(ids))]
    cuts = np.cumsum([0, *sizes])
    return [order[a:b] for a, b in zip(cuts, cuts[1:])]
