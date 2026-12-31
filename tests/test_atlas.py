"""The ATLAS loader and the defacing rule, on made-up volumes."""
import gzip
import inspect

import nibabel as nib
import numpy as np
import pandas as pd
import pytest

from bmdr import atlas
from bmdr.config import load_config

CFG = load_config()["atlas"]


def head(rng):
    """A fake head slice: noisy tissue inside, faint noise outside, nothing exactly blank."""
    x, y = np.mgrid[:197, :233]
    tissue = ((x - 98) / 80) ** 2 + ((y - 117) / 98) ** 2 <= 1
    return (np.where(tissue, 80, 2) + rng.uniform(0.1, 5, (197, 233))).astype(np.float32)


def nifti(array, slope=None, inter=None):
    img = nib.Nifti1Image(array, np.eye(4))
    img.header.set_slope_inter(slope, inter)
    data = bytearray(img.to_bytes())
    if slope is not None:  # nibabel blanks these when saving, so write them straight into the header
        data[112:120] = np.array([slope, inter], "<f4").tobytes()
    return gzip.compress(bytes(data))


def test_brightness_scale_factor_is_applied():
    raw = np.arange(24, dtype=np.int16).reshape(2, 3, 4)
    plain, _ = atlas.read_volume(nifti(raw))
    scaled, _ = atlas.read_volume(nifti(raw, 0.5, 10))
    np.testing.assert_allclose(plain, raw)
    np.testing.assert_allclose(scaled, raw * 0.5 + 10)
    assert atlas.scale_factor(nifti(raw, 0.5, 10)) == (0.5, 10)
    assert atlas.scale_factor(nifti(raw)) == (None, None)


@pytest.mark.parametrize("scaling", atlas.SCALINGS)
def test_scaling_does_not_change_the_model_input(scaling):
    s = head(np.random.default_rng(0))
    np.testing.assert_allclose(atlas.model_input(s, CFG, scaling), atlas.model_input(s * 0.01 + 7, CFG, scaling), atol=1e-3)


@pytest.mark.parametrize("scaling", atlas.SCALINGS)
def test_model_input_shape_range_and_orientation(scaling):
    s = head(np.random.default_rng(0))
    s[90:106, 190:206] = 300  # bright spot near the front of the head (high y)
    s[20:36, 110:126] = 300   # and one at low x
    out = atlas.model_input(s, CFG, scaling)
    assert out.shape == (128, 128) and out.min() >= 0 and out.max() <= 1
    assert out[:40, 50:78].max() == pytest.approx(1, abs=0.01)   # front is at the top
    assert out[50:75, 15:40].max() == pytest.approx(1, abs=0.01)  # low x is on the left


def test_mask_lines_up_with_image():
    s, m = np.zeros((197, 233), np.float32), np.zeros((197, 233))
    s[60:90, 100:140] = 1
    m[60:90, 100:140] = 1
    agree = (atlas.model_input(s, CFG, "slice") >= 0.5) == atlas.model_mask(m)
    assert agree.all() and atlas.model_mask(m).any()


def test_clean_head_is_kept_and_cut_brain_is_excluded():
    s = head(np.random.default_rng(1))
    assert atlas.defacing_damage(s, 0, CFG) == 0
    s[80:110, 170:215] = 0  # cut from the front into the brain
    area = atlas.defacing_damage(s, 0, CFG)
    assert area > 500 and atlas.is_damaged(area, CFG)


def test_hole_not_touching_the_outside_is_still_found():
    s = head(np.random.default_rng(1))
    s[60:80, 150:170] = 0
    assert atlas.defacing_damage(s, 0, CFG) == 400


def test_cut_outside_the_brain_and_specks_are_kept():
    s = head(np.random.default_rng(1))
    s[:, 205:] = 0          # face side of the skull only
    s[60:140:4, 100] = 0    # single blank pixels in the brain
    assert atlas.defacing_damage(s, 0, CFG) == 0


def test_dark_lesion_or_fluid_is_not_mistaken_for_damage():
    rng = np.random.default_rng(2)
    s = head(rng)
    s[60:100, 90:130] = rng.uniform(0.01, 1, (40, 40))  # very dark but noisy, like an old stroke
    assert atlas.defacing_damage(s, 0, CFG) == 0


def test_exclusion_limit_comes_from_config():
    assert not atlas.is_damaged(49, CFG) and atlas.is_damaged(50, CFG)


def test_the_rule_cannot_see_lesion_masks():
    for f in (atlas.defacing_damage, atlas.is_damaged, atlas.brain_ellipse):
        assert not any("mask" in p or "lesion" in p for p in inspect.signature(f).parameters)


def test_load_prepared_drops_excluded_scans(tmp_path):
    ids = ["a", "b", "c"]
    images = np.arange(3)[:, None, None] * np.ones((3, 4, 4))
    np.savez(tmp_path / "images.npz", ids=ids, images_brain=images, images_slice=images + 10)
    np.savez(tmp_path / "masks.npz", ids=ids, masks=images > 1)
    pd.DataFrame({"scan": ids, "excluded": [False, True, False]}).to_csv(tmp_path / "scans.csv", index=False)
    got, kept, masks = atlas.load_prepared(tmp_path, with_masks=True, scaling="brain")
    assert kept == ["a", "c"] and got[1, 0, 0] == 2 and masks[1].all() and not masks[0].any()
    assert atlas.load_prepared(tmp_path, with_masks=False, scaling="slice")[2] is None
    assert atlas.load_prepared(tmp_path, with_masks=False, scaling="slice")[0][1, 0, 0] == 12
    with pytest.raises(ValueError):
        atlas.load_prepared(tmp_path, with_masks=False, scaling="other")
    pd.DataFrame({"scan": ["a", "c", "b"], "excluded": False}).to_csv(tmp_path / "scans.csv", index=False)
    with pytest.raises(ValueError):
        atlas.load_prepared(tmp_path, with_masks=False, scaling="slice")


def test_bright_scalp_changes_the_slice_scaling_but_not_the_brain_scaling():
    s = head(np.random.default_rng(3))
    x, y = np.mgrid[:197, :233]
    r = ((x - 98) / 80) ** 2 + ((y - 117) / 98) ** 2
    bright = np.where((r > 0.85) & (r <= 1), s * 5, s).astype(np.float32)  # a ring outside the brain oval
    middle = (slice(50, 78), slice(50, 78))
    change = {k: np.abs(atlas.model_input(s, CFG, k) - atlas.model_input(bright, CFG, k))[middle].max()
              for k in atlas.SCALINGS}
    assert change["brain"] < 1e-6 and change["slice"] > 0.5


def test_main_scaling_is_the_recorded_decision():
    assert (CFG["main_scaling"], CFG["comparison_scaling"]) == ("brain", "slice")


def test_model_grid_oval_matches_the_full_size_oval():
    full = atlas.brain_ellipse((197, 233), CFG)
    oval = atlas.model_brain_oval(CFG)
    assert oval.sum() * (233 / 128) ** 2 == pytest.approx(full.sum(), rel=0.02)
    # a slice that is bright only inside the full-size oval must be bright exactly there on the model grid
    np.testing.assert_array_equal(atlas.model_input(full.astype(np.float32), CFG, "slice") >= 0.5, oval)
    row, col = np.argwhere(oval).mean(0)
    # low x is on the left and low y at the bottom; the image is padded by 18 columns on the left
    assert col == pytest.approx((98 + 18 + 0.5) * 128 / 233 - 0.5, abs=0.6)
    assert row == pytest.approx((232 - 117 + 0.5) * 128 / 233 - 0.5, abs=0.6)
