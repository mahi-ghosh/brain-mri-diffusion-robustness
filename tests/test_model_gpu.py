"""Checks on the real pretrained model, with a shortened diffusion schedule to save time."""
import numpy as np
import pytest
import torch

from bmdr.config import REPO_ROOT, load_config
from bmdr.damage import apply_damage, damage_plan
from bmdr.model import anomaly_maps, load_model
from bmdr.synthetic import make_dataset

cfg = load_config()
pytestmark = [pytest.mark.gpu, pytest.mark.skipif(
    not torch.cuda.is_available() or not (REPO_ROOT / cfg["model"]["weights"]).exists(), reason="needs GPU and weights")]


@pytest.fixture(scope="module")
def model():
    cfg["model"].update(cfg["synthetic"]["short_schedule"])
    return load_model(cfg)


@pytest.fixture(scope="module")
def images():
    return make_dataset(2, 0, lesion_radii=[7, 14])[0]


def test_same_seed_is_identical_and_other_seed_differs(model, images):
    a, b, c = (anomaly_maps(model, images, s, 2) for s in (0, 0, 1))
    assert a.shape == images.shape and np.isfinite(a).all() and a.min() >= 0
    assert np.array_equal(a, b) and not np.array_equal(a, c)


def test_published_masking_threshold_runs(model, images):
    assert model.masking_threshold == 0.13  # this setting crashes in the original code
    anomaly_maps(model, images, 0, 2)


def test_map_is_zero_outside_the_internal_mask(model, images):
    maps, details = anomaly_maps(model, images, 0, 2, return_details=True)
    assert (maps[details["mask"] == 0] == 0).all() and maps.max() > 0


def test_every_damage_level_fits_the_real_weights(model):
    clean = {k: v.detach().clone() for k, v in model.unet.state_dict().items()}
    for kind, level, seed in damage_plan(cfg)[1:]:
        out = apply_damage(clean, kind, level, seed)
        assert out.keys() == clean.keys() and all(torch.isfinite(v).all() for v in out.values())
        assert any(not torch.equal(out[k], clean[k]) for k in clean)


def test_saved_batches_are_reused_only_when_nothing_changed(model, images, tmp_path):
    first, details = anomaly_maps(model, images, 0, 2, return_details=True, cache_dir=tmp_path)
    assert np.array_equal(first, anomaly_maps(model, images, 0, 2)) and len(list(tmp_path.glob("*.npz"))) == 1
    again, stored = anomaly_maps(model, images, 0, 2, return_details=True, cache_dir=tmp_path)
    assert np.array_equal(first, again) and all(np.array_equal(details[k], stored[k]) for k in details)
    assert len(list(tmp_path.glob("*.npz"))) == 1
    try:
        model.masking_threshold = 0.2
        anomaly_maps(model, images, 0, 2, cache_dir=tmp_path)
    finally:
        model.masking_threshold = 0.13
    anomaly_maps(model, images * 0.9, 0, 2, cache_dir=tmp_path)
    assert len(list(tmp_path.glob("*.npz"))) == 3  # another threshold, then other images: both recomputed
