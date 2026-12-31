"""The Stage 1 summaries, on made-up maps where the right answer is known."""
import numpy as np
import pandas as pd
import pytest

from bmdr.config import load_config
from bmdr.metrics import score_lesions
from bmdr.stage1 import chance_detection, lesion_summary, patient_interval

CFG = load_config()


def cases(n=30, seeing=True):
    """One 6x6 lesion per patient, at a different place each time."""
    masks = np.zeros((n, 64, 64), bool)
    for i in range(n):
        masks[i, 8 * (i // 8):8 * (i // 8) + 6, 8 * (i % 8):8 * (i % 8) + 6] = True
    return (masks.astype(float) if seeing else np.ones_like(masks, float)), masks, [f"p{i}" for i in range(n)]


def summary(maps, masks, ids):
    m = CFG["metrics"]
    rows = [{"case": c, **r, "reachable": 1.0} for i, c in enumerate(ids) for r in
            score_lesions(maps[i] > 0.5, masks[i], m["min_overlap_fraction"], m["size_bin_edges"], m["size_bin_names"])]
    chance = chance_detection(maps, masks, ids, 0.5, CFG)
    return lesion_summary(pd.DataFrame(rows).merge(chance, on=["case", "lesion"]), CFG).set_index("size")


def test_a_detector_that_sees_lesions_beats_chance():
    s = summary(*cases())
    assert s.loc["all", "detected"] == 1 and s.loc["all", "chance"] == 0 and not s.loc["all", "too_few"]


def test_a_detector_that_flags_everything_does_not_beat_chance():
    s = summary(*cases(seeing=False))
    assert s.loc["all", "detected"] == 1 and s.loc["all", "chance"] == 1 and s.loc["all", "too_few"]


def test_low_detection_is_reported_as_too_few():
    maps, masks, ids = cases()
    maps[3:] = 0  # only 3 of 30 lesions are found
    s = summary(maps, masks, ids)
    assert s.loc["all", "detected"] == pytest.approx(0.1) and s.loc["all", "too_few"]


def test_interval_resamples_patients_not_lesions():
    values = np.repeat([0, 1] * 10, 50)  # 20 patients with 50 identical lesions each
    mean, lo, hi = patient_interval(np.repeat(np.arange(20), 50), values, 2000)
    assert mean == 0.5 and 0.35 < hi - lo < 0.6  # exact value about 0.44, in steps of 0.05; treating 1000 lesions as independent would give about 0.06
