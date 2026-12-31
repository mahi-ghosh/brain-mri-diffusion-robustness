import inspect
import math

import numpy as np
import pytest

from bmdr import thresholds as T
from bmdr.config import load_config

CFG = load_config()


def test_voxel_threshold_never_exceeds_allowed_share():
    rng = np.random.default_rng(0)
    maps, fg = rng.random((5, 40, 40)), np.ones((5, 40, 40), bool)
    for fpr in (0.01, 0.05, 0.2):
        share = (maps > T.voxel_fpr_threshold(maps, fg, fpr)).mean()
        assert fpr - 0.001 <= share <= fpr


def test_voxel_threshold_with_many_ties():
    maps = np.zeros((1, 10, 10)); maps[0, 0, :3] = 1
    assert (maps > T.voxel_fpr_threshold(maps, np.ones_like(maps, bool), 0.05)).mean() <= 0.05


def test_background_is_ignored():
    maps = np.zeros((1, 10, 10)); maps[0, :5] = np.arange(50).reshape(5, 10); maps[0, 5:] = 1e6
    fg = np.zeros_like(maps, bool); fg[0, :5] = True
    assert T.voxel_fpr_threshold(maps, fg, 0.1) < 50
    assert T.slice_conformal_threshold(np.repeat(maps, 30, 0), np.repeat(fg, 30, 0), 0.1) == 49


@pytest.mark.parametrize("n,alpha,k", [(19, 0.05, 19), (45, 0.05, 44), (9, 0.1, 9), (99, 0.1, 90), (10, 0.05, 11)])
def test_conformal_rank(n, alpha, k):
    assert T.conformal_rank(n, alpha) == k


def test_conformal_rank_matches_exact_arithmetic():
    from fractions import Fraction
    for pct in (1, 5, 10, 20):
        for n in range(1, 400):
            assert T.conformal_rank(n, pct / 100) == math.ceil((n + 1) * (1 - Fraction(pct, 100)))


def test_conformal_picks_kth_smallest_maximum():
    maps = np.zeros((19, 4, 4)); maps[:, 1, 1] = np.random.default_rng(0).permutation(19) + 1
    assert T.slice_conformal_threshold(maps, np.ones_like(maps, bool), 0.1) == 18


def test_conformal_too_few_scans_flags_nothing():
    assert T.slice_conformal_threshold(np.ones((10, 4, 4)), np.ones((10, 4, 4), bool), 0.05) == float("inf")


def test_conformal_promise_holds_on_new_slices():
    rng = np.random.default_rng(1)
    fg = np.ones((20, 4, 4), bool)
    rate = [(rng.random((20, 4, 4)).max((1, 2)) > T.slice_conformal_threshold(rng.random((20, 4, 4)), fg, 0.1)).mean()
            for _ in range(1500)]
    assert 0.08 < np.mean(rate) <= 0.105  # the exact expected value here is 2/21 = 0.095


def test_no_function_accepts_a_lesion_mask():
    for _, f in inspect.getmembers(T, inspect.isfunction):
        assert not any("mask" in p or "lesion" in p or "label" in p for p in inspect.signature(f).parameters)


def test_no_brain_pixels_is_an_error():
    with pytest.raises(ValueError):
        T.voxel_fpr_threshold(np.ones((1, 4, 4)), np.zeros((1, 4, 4), bool), 0.1)


def test_brain_oval_ignores_brightness_and_whole_image_uses_it():
    images = np.random.default_rng(0).random((2, 128, 128))
    images[1] = 0
    c = T.counted_pixels(images, CFG)
    assert list(c) == ["brain_oval", "whole_image"]          # the first one is the main analysis
    assert (c["brain_oval"][0] == c["brain_oval"][1]).all() and c["brain_oval"][0].any()
    assert (c["whole_image"] == (images > CFG["thresholds"]["foreground_intensity"])).all()


def test_scores_outside_the_oval_cannot_move_the_main_thresholds():
    rng = np.random.default_rng(1)
    images, maps = np.full((12, 128, 128), 0.5), rng.random((12, 128, 128))
    before = T.calibrate(maps, images, CFG)
    scalp = np.where(T.counted_pixels(images, CFG)["brain_oval"], maps, 50)
    after = T.calibrate(scalp, images, CFG)
    for rule in ("voxel_fpr", "slice_conformal"):
        assert before["brain_oval", rule] == after["brain_oval", rule]
        assert after["whole_image", rule] == 50
