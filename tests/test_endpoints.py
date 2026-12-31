"""Hand-made tables where every endpoint can be worked out by eye."""
import pandas as pd
import pytest

from bmdr.endpoints import endpoints, floor, paired_found


def lesions(found):
    return pd.DataFrame([{"counting": "brain_oval", "rule": "voxel_fpr", "policy": p, "case": f"p{i}", "lesion": 1, "size_bin": "small",
                          "found_10": bool(f)} for p in ("a_keep", "b_recalibrated") for i, f in enumerate(found)])


def slices(pixels):
    return pd.DataFrame([{"counting": "brain_oval", "rule": "voxel_fpr", "policy": "a_keep", "cohort": "healthy_test", "case": f"h{i}",
                          "false_px": p, "healthy_px": 100} for i, p in enumerate(pixels)])


L = {"s0": lesions([1, 1, 0, 0] * 10), "s1": lesions([1, 0, 1, 1] * 10), "s2": lesions([1, 1, 0, 0] * 10)}
S = {"s0": slices([1] * 20), "s1": slices([3] * 20), "s2": slices([0] * 20)}


def test_floor_is_the_largest_pair():
    f = floor(L, S, ["small"]).set_index(["endpoint", "policy", "size"])["floor"]
    assert f["E1", "a_keep", "all"] == pytest.approx(0.25)  # 50% against 75%
    assert f["E3", "a_keep", "all"] == pytest.approx(0.50)  # two of four gained is worse than one of four lost
    assert f["E2", "a_keep", "all"] == pytest.approx(0.03)


def run(found, pixels):
    t = endpoints(lesions(found), slices(pixels), L["s0"], S["s0"], floor(L, S, ["small"]), ["small"], 200)
    return t[(t["policy"] == "a_keep") & (t["size"] == "all")].set_index("what")


def test_sign_and_verdict():
    t = run([0, 0, 0, 0] * 10, [9] * 20)
    assert t.loc["change in lesions found", "value"] == pytest.approx(-0.5) and t.loc["change in lesions found", "beyond"]
    assert t.loc["change in healthy pixels flagged", "value"] == pytest.approx(0.08) and t.loc["change in healthy pixels flagged", "beyond"]
    assert t.loc["lost", "value"] == pytest.approx(0.5) and not t.loc["lost", "beyond"]  # equal to the floor is not beyond it
    assert t.loc["gained", "value"] == 0


def test_a_clear_change_inside_the_floor_is_not_beyond_it():
    t = run([1, 0, 0, 0] + [1, 1, 0, 0] * 9, [2] * 20)
    assert t.loc["change in healthy pixels flagged", "low"] > 0 and not t.loc["change in healthy pixels flagged", "beyond"]
    assert not t.loc["change in lesions found", "beyond"]


def test_a_large_change_with_an_interval_touching_zero_is_not_beyond():
    pixels = [101] + [1] * 19  # one odd scan carries the whole change
    t = run([1, 1, 0, 0] * 10, pixels).loc["change in healthy pixels flagged"]
    assert t["value"] == pytest.approx(0.05) and t["value"] > t["floor"] and t["low"] == 0 and not t["beyond"]


def test_different_lesions_are_refused():
    with pytest.raises(ValueError):
        paired_found(L["s0"], lesions([1, 0]), "a_keep")
