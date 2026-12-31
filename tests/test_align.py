"""Alignment on a made-up head: does it undo a known move, keep blanked areas blank, and repeat exactly?"""
import ants
import numpy as np
import pytest

from bmdr.align import align_to_template
from bmdr.config import load_config

CFG = {**load_config()["align"], "n4_iterations": [5], "n4_tolerance": 0.001}


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    folder = tmp_path_factory.mktemp("align")
    x, y, z = np.mgrid[:80, :96, :80].astype(np.float32)
    r = lambda c, s: sum(((a - b) / d) ** 2 for a, b, d in zip((x, y, z), c, s))  # noqa: E731
    head = np.where(r((40, 48, 40), (30, 38, 30)) < 1, 60, 0) + np.where(r((40, 48, 40), (25, 32, 25)) < 1, 40, 0)
    head = head - np.where(r((48, 40, 44), (6, 10, 6)) < 1, 70, 0) + np.random.default_rng(0).uniform(1, 4, head.shape)
    spacing = (2.0, 2.0, 2.0)
    template = ants.from_numpy(head.astype(np.float32), spacing=spacing)
    moved = np.roll(head, (4, -3, 2), (0, 1, 2)).astype(np.float32)
    moved[40:50, 70:92, 38:48] = 0  # a defacing cut, near the front
    ants.image_write(template, str(folder / "t.nii.gz"))
    ants.image_write(ants.from_numpy(moved, spacing=spacing), str(folder / "s.nii.gz"))
    run = lambda: align_to_template(folder / "s.nii.gz", folder / "t.nii.gz", CFG)  # noqa: E731
    return head, run(), run()


def test_known_move_is_undone(result):
    head, (out, _, score, _), _ = result
    assert out.shape == head.shape and score > 0.9
    centre = lambda v: np.array([np.average(i, weights=v > 50) for i in np.indices(v.shape)])  # noqa: E731
    np.testing.assert_allclose(centre(out), centre(head), atol=1)


def test_defacing_cut_is_still_one_exact_value(result):
    _, (out, blank, _, _), _ = result
    cut = out[38:44, 76:88, 38:44]  # the middle of the cut, after undoing the move
    assert (cut == blank).mean() > 0.9
    assert (out[30:50, 40:60, 25:35] > blank).all()  # tissue is never blank


def test_repeat_is_identical(result):
    _, first, second = result
    assert np.array_equal(first[0], second[0]) and first[3] == second[3]


def test_seed_zero_is_refused():
    with pytest.raises(ValueError):
        align_to_template("unused", "unused", {**CFG, "seed": 0})
