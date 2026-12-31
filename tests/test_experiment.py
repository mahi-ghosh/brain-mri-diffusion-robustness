"""The experiment runner, using a tiny stand-in for the model so it is fast and exact."""
import copy

import numpy as np
import pandas as pd
import pytest
import torch

from bmdr import experiment
from bmdr.atlas import model_brain_oval
from bmdr.config import load_config
from bmdr.experiment import Cohort
from bmdr.splits import check_not_trained_on, published_heldout_ids, split_healthy, training_ids
from bmdr.synthetic import make_dataset


class Stub(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.unet = torch.nn.Linear(6, 6)


@pytest.fixture
def setup(monkeypatch):
    def fake_maps(model, images, seed, batch_size):  # dark brain areas score high; weights change the scale
        return np.where(images > 0.05, 1 - images, 0) * float(model.unet.weight.detach().abs().sum())
    monkeypatch.setattr(experiment, "anomaly_maps", fake_maps)
    cohorts = []
    for i, (n, radii) in enumerate([(12, None), (4, None), (6, [3, 7, 14])]):
        images, masks = make_dataset(n, i, 64, radii)
        cohorts.append(Cohort(images, [f"c{i}_{j}" for j in range(n)], masks if radii else None))
    return load_config(), Stub(), cohorts


def test_run_outputs_and_restores_model(setup, tmp_path):
    cfg, model, cohorts = setup
    before = copy.deepcopy(model.unet.state_dict())
    t = experiment.run(cfg, model, *cohorts, tmp_path, log=lambda _: None)
    assert all(torch.equal(before[k], v) for k, v in model.unet.state_dict().items())
    assert len(t["thresholds"]) == 13 * 2 * 2 * 2  # models, policies, countings, rules
    assert (t["lesions"].query("damage == 'none'")["flip"] == "same").all()
    kept = t["thresholds"].query("policy == 'keep_baseline'").groupby(["counting", "rule"])["threshold"].nunique()
    assert (kept == 1).all()
    assert t["thresholds"].query("policy == 'recalibrated' and rule == 'voxel_fpr' and counting == 'brain_oval'")["threshold"].nunique() > 5
    # damage here only rescales the map, so recalibrating must undo it completely
    assert (t["lesions"].query("policy == 'recalibrated'")["flip"] == "same").all()
    assert len(pd.read_csv(tmp_path / "lesions.csv")) == len(t["lesions"])
    assert (tmp_path / "config.yaml").exists()


def test_reachable_share_and_zero_threshold_warning(setup, tmp_path, monkeypatch):
    cfg, model, cohorts = setup
    messages = []
    monkeypatch.setattr(experiment, "anomaly_maps", lambda model, images, seed, bs: np.zeros_like(images))
    t = experiment.run(cfg, model, *cohorts, tmp_path, log=messages.append)
    assert (t["lesions"]["reachable"] == 0).all() and not t["lesions"]["detected"].any()
    assert any("threshold is 0" in m for m in messages)


def test_changing_lesion_masks_never_changes_thresholds(setup, tmp_path):
    cfg, model, (cal, healthy, lesion) = setup
    a = experiment.run(cfg, model, cal, healthy, lesion, tmp_path / "a", log=lambda _: None)["thresholds"]
    other = Cohort(lesion.images, lesion.ids, ~lesion.masks)
    b = experiment.run(cfg, model, cal, healthy, other, tmp_path / "b", log=lambda _: None)["thresholds"]
    pd.testing.assert_frame_equal(a, b)


def test_scalp_flags_count_only_in_the_whole_image_analysis_and_lesions_are_scored_in_full(setup, tmp_path, monkeypatch):
    cfg, model, _ = setup
    oval = model_brain_oval(cfg["atlas"])
    images = np.full((12, 128, 128), 0.5, np.float32)
    maps = np.full((12, 128, 128), 0.1, np.float32)
    maps[:, ~oval] = 0.9                                     # everything outside the oval looks odd
    mask = np.zeros((1, 128, 128), bool)
    row = 64
    left = int(np.flatnonzero(oval[row])[0])
    mask[0, row - 2:row + 2, left - 10:left + 10] = True     # a lesion lying across the edge of the oval
    monkeypatch.setattr(experiment, "anomaly_maps", lambda m, x, seed, bs: maps[:len(x)])
    cfg["damage"].update(quantization_bits=[], pruning_percent=[], noise_std_fraction=[])
    t = experiment.run(cfg, model, Cohort(images, [f"a{i}" for i in range(12)]), Cohort(images[:3], ["h0", "h1", "h2"]),
                       Cohort(images[:1], ["s"], mask), tmp_path, log=lambda _: None)
    thr = t["thresholds"].groupby("counting")["threshold"].max()
    assert thr["brain_oval"] == pytest.approx(0.1) and thr["whole_image"] == pytest.approx(0.9)
    main = t["slices"].query("counting == 'brain_oval'")
    assert (main["false_px"] == 0).all()                     # 0.9 is above the threshold, but outside the oval
    healthy = main.query("cohort == 'healthy_test'")
    assert (healthy["healthy_px"] == oval.sum()).all()
    lesion = t["lesions"].query("counting == 'brain_oval'")
    outside = (mask[0] & ~oval).sum()
    assert outside > 0 and (lesion["size_px"] == 80).all() and np.allclose(lesion["overlap"], outside / 80)


def test_unsafe_cohorts_rejected(setup, tmp_path):
    cfg, model, (cal, healthy, lesion) = setup
    with pytest.raises(ValueError, match="without lesion masks"):
        experiment.run(cfg, model, lesion, healthy, lesion, tmp_path)
    with pytest.raises(ValueError, match="both"):
        experiment.run(cfg, model, cal, cal, lesion, tmp_path)


def test_training_scans_are_blocked():
    assert len(training_ids()) == 581 + 131
    held = published_heldout_ids()
    assert (len(held["val"]), len(held["test"])) == (15, 30)
    check_not_trained_on(held["val"] | held["test"])
    with pytest.raises(ValueError, match="used to train"):
        check_not_trained_on(["IXI002-Guys-0828-T1.nii.gz"])


def test_healthy_split_is_fixed_and_never_overlaps():
    ids = [f"sub-{i}" for i in range(30)]
    groups = split_healthy(ids, [5, 10, 12], seed=0)
    assert [len(g) for g in groups] == [5, 10, 12] and len(set(sum(groups, []))) == 27
    assert groups == split_healthy(ids[::-1], [5, 10, 12], seed=0) != split_healthy(ids, [5, 10, 12], seed=1)
    with pytest.raises(ValueError):
        split_healthy(ids, [31], seed=0)


def test_atlas_and_dlbs_scans_pass_the_training_check():
    check_not_trained_on(["sub-r001s002", "sub-1003"])
