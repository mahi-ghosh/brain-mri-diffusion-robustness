import numpy as np
import pytest

from bmdr.metrics import flip, score_lesions, score_slice, size_bin

BINS = ([71, 570], ["small", "medium", "large"])


def grid(*boxes, size=40):
    a = np.zeros((size, size), bool)
    for y0, y1, x0, x1 in boxes:
        a[y0:y1, x0:x1] = True
    return a


def test_diagonal_touch_is_one_lesion_but_gap_is_two():
    assert len(score_lesions(grid(), grid((0, 2, 0, 2), (2, 4, 2, 4)), 0.1, *BINS)) == 1
    assert len(score_lesions(grid(), grid((0, 2, 0, 2), (3, 5, 3, 5)), 0.1, *BINS)) == 2


@pytest.mark.parametrize("hit,detected", [(0, False), (9, False), (10, True), (11, True)])
def test_overlap_boundary(hit, detected):
    flagged = np.zeros((40, 40), bool); flagged[0, :hit] = True
    row, = score_lesions(flagged, grid((0, 5, 0, 20)), 0.1, *BINS)  # 100-pixel lesion, needs 10
    assert row["detected"] == detected and row["overlap"] == hit / 100


def test_every_fraction_boundary_is_exact():
    for size in range(1, 40):
        mask = np.zeros((40, 40), bool); mask[0, :size] = True
        for tenths in range(1, 11):
            for hit in range(size + 1):
                flagged = np.zeros_like(mask); flagged[0, :hit] = True
                got = score_lesions(flagged, mask, tenths / 10, *BINS)[0]["detected"]
                assert got == (hit > 0 and 10 * hit >= tenths * size)


def test_zero_fraction_still_needs_one_pixel():
    assert not score_lesions(grid(), grid((0, 5, 0, 5)), 0.0, *BINS)[0]["detected"]


def test_lesions_are_judged_separately():
    rows = score_lesions(grid((0, 3, 0, 3)), grid((0, 3, 0, 3), (10, 13, 10, 13)), 0.1, *BINS)
    assert [r["detected"] for r in rows] == [True, False]


def test_size_bins_match_paper_edges():
    assert [size_bin(s, *BINS) for s in (1, 70, 71, 569, 570, 9999)] == ["small"] * 2 + ["medium"] * 2 + ["large"] * 2
    with pytest.raises(ValueError):
        size_bin(5, [71], ["a", "b", "c"])


def test_no_lesion_gives_no_rows():
    assert score_lesions(grid((0, 5, 0, 5)), grid(), 0.1, *BINS) == []


def test_false_alarms_skip_lesion_and_background():
    brain, lesion = grid((0, 20, 0, 20)), grid((0, 5, 0, 5))
    flagged = grid((0, 5, 0, 5), (10, 12, 10, 12), (15, 16, 15, 16), (30, 35, 30, 35))
    s = score_slice(flagged, brain, lesion)
    assert s == {"false_px": 5, "healthy_px": 375, "false_blobs": 2, "any_flag": True}


def test_flip():
    assert [flip(True, False), flip(False, True), flip(True, True), flip(False, False)] == ["lost", "gained", "same", "same"]


def test_shape_mismatch_rejected():
    with pytest.raises(ValueError):
        score_lesions(np.zeros((4, 4), bool), np.zeros((5, 5), bool), 0.1, *BINS)
