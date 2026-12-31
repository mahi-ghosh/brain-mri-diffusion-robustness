"""Stage 2 plan, scoring, healthy-scan signals and safety pauses, on small made-up arrays."""
import copy
import json
import shutil
import sys

import numpy as np
import pandas as pd
import pytest
import torch

from bmdr.config import REPO_ROOT, load_config
from bmdr.damage import add_noise, damage_check, prune, quantize, relative_change
from bmdr.experiment import Cohort
from bmdr.metrics import score_lesions
from bmdr.stage1 import chance_detection
from bmdr.stage2 import (SIGNALS, Guard, extension_runs, healthy_signals, model_name, noise_floor, output_status, paired_difference, score_lesion_maps,
                         substages, summarise_lesions)

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import check_stage2  # noqa: E402
import run_stage1  # noqa: E402
import run_stage2  # noqa: E402
from bmdr import record  # noqa: E402
from bmdr.record import read_manifest  # noqa: E402

cfg = load_config()
KEY = ("a_keep", "brain_oval", "voxel_fpr")


def test_plan_order_and_seeds():
    p = substages(cfg)
    assert [r[3] for r in p["2a"]] == [1, 2] and all(r[0] == "none" for r in p["2a"])
    assert [[r[1] for r in p[k]] for k in ("2b", "2c", "2d")] == [[8, 3, 6, 4], [10, 70, 30, 50], [0.01, 0.3, 0.03, 0.1]]
    assert all(r[3] == 0 for k in ("2b", "2c", "2d") for r in p[k])
    assert len({model_name(*r) for v in p.values() for r in v}) == 14
    extra = copy.deepcopy(cfg)
    extra["seeds"]["damage"] = [0, 1]
    assert len(substages(extra)["2d"]) == 8  # more noise draws only need a config change
    extra["stage2"]["undamaged_extra_seeds"] = [0]
    with pytest.raises(ValueError):
        substages(extra)


def test_block_4_is_the_approved_list_and_repeats_nothing():
    listed = load_config(REPO_ROOT / "configs" / "block4.yaml")
    runs = extension_runs(listed, cfg)
    assert [model_name(*r) for r in runs] == [
        "noise_0.3_draw1", "noise_0.3_draw2", "quantization_5", "pruning_20", "noise_0.17_draw0", "pruning_40", "quantization_7",
        "noise_0.055_draw0", "pruning_60", "noise_0.017_draw0"]
    assert all(r[3] == 0 for r in runs)
    for bad in (listed["runs"] + listed["runs"][:1], [{"kind": "pruning", "level": 10, "damage_seed": 0}]):
        with pytest.raises(ValueError):
            extension_runs({"runs": bad}, cfg)


def test_damage_check_measures_the_real_damage():
    g = torch.Generator().manual_seed(0)
    w = {"a": torch.randn(16, 5000, generator=g), "b": 3 * torch.randn(16, 5000, generator=g), "bias": torch.randn(16)}
    p = pd.DataFrame(damage_check(w, prune(w, 30)))
    assert list(p["tensor"]) == ["a", "b"] and p["zero_after"].sum() / p["weights"].sum() == pytest.approx(0.30, abs=1e-4)
    q = {b: pd.DataFrame(damage_check(w, quantize(w, b))) for b in (8, 3)}
    assert q[3]["most_values_in_a_channel"].max() == 7 and q[8]["most_values_in_a_channel"].max() <= 255
    assert (q[8]["change_over_std"] < q[3]["change_over_std"]).all()
    n = pd.DataFrame(damage_check(w, add_noise(w, 0.1, 0)))
    assert np.allclose(n["change_over_std"], 0.1, rtol=0.02)


@pytest.fixture
def lesion_data():
    rng = np.random.default_rng(0)
    masks = np.zeros((30, 128, 128), bool)
    for i in range(30):
        masks[i, 40:44 + i, 30:36] = True
        masks[i, 90, 100] = True
    return rng.random((30, 128, 128)).astype(np.float32), masks, [f"sub-r001s{i:03d}" for i in range(30)]


def test_lesion_scores_match_the_tested_stage1_code(lesion_data):
    maps, masks, ids = lesion_data
    m = cfg["metrics"]
    got = score_lesion_maps(maps, masks, ids, {KEY: 0.9}, cfg)
    for f, p in ((0.1, 10), (0.5, 50)):
        want = [r for i in range(30) for r in score_lesions(maps[i] > 0.9, masks[i], f, m["size_bin_edges"], m["size_bin_names"])]
        assert list(got[f"found_{p}"]) == [r["detected"] for r in want] and np.allclose(got["overlap"], [r["overlap"] for r in want])
    assert np.allclose(got["chance_10"], chance_detection(maps, masks, ids, 0.9, cfg)["chance"])
    flipped = [r["detected"] for i in range(30) for r in score_lesions(maps[i][:, ::-1] > 0.9, masks[i], 0.1, m["size_bin_edges"], m["size_bin_names"])]
    assert list(got["mirror_10"].astype(bool)) == flipped and got["mirror_usable"].all()


def test_summary_loss_and_flips(lesion_data):
    maps, masks, ids = lesion_data
    before = score_lesion_maps(maps + 1, masks, ids, {KEY: 0.5}, cfg)
    after = score_lesion_maps(np.where(np.arange(30)[:, None, None] < 15, 0, maps + 1), masks, ids, {KEY: 0.5}, cfg)
    s = summarise_lesions(after, before, cfg).set_index(["overlap", "size"])
    row = s.loc[(0.1, "all")]
    assert (row["found"], row["loss"], row["lost"], row["gained"]) == (0.5, 0.5, 30, 0) and row["loss_low"] > 0.2
    assert summarise_lesions(before, before, cfg)["loss"].eq(0).all()
    with pytest.raises(ValueError):
        summarise_lesions(before, before.iloc[1:], cfg)


def test_healthy_signals_and_paired_difference():
    oval = np.zeros((8, 8), bool)
    oval[2:6, 2:6] = True
    images = np.full((2, 8, 8), 0.5)
    maps = np.zeros((2, 8, 8))
    maps[0, 2, 2:6], maps[:, 0, 0] = 0.4, 9  # the 9 lies outside the oval and must not count
    d = {"x_rec_orig": images - 0.1, "mask": (maps > 0).astype(float)}
    s = healthy_signals(maps, d, images, ["p", "q"], oval, 0.3)
    assert np.allclose(s["recon_error"], 0.1) and list(s["maximum"]) == [0.4, 0]
    assert list(s["flagged_share"]) == [0.25, 0] and list(s["mask_share"]) == [0.25, 0]
    assert (paired_difference(s, s.iloc[::-1])[SIGNALS] == 0).all().all()  # matched by person, not by row
    with pytest.raises(ValueError):
        paired_difference(s, s.iloc[:1])


def test_failed_and_collapsed_models_are_recognised():
    rng, oval = np.random.default_rng(0), np.ones((16, 16), bool)
    x = rng.random((4, 16, 16))
    good = {"x_rec_orig": x + 0.05 * rng.random(x.shape)}
    assert output_status(x, good, x, oval, 0.2)[0] == "ok"
    assert output_status(x, {"x_rec_orig": np.full_like(x, 0.3)}, x, oval, 0.2)[0] == "collapsed"
    assert output_status(x, {"x_rec_orig": rng.random(x.shape)}, x, oval, 0.2)[0] == "collapsed"
    broken = x.copy()
    broken[0, 0, 0] = np.nan
    assert output_status(broken, good, x, oval, 0.2)[0] == "failed"


def test_guard_pauses_for_heat_and_warns_about_disk_space():
    now, log = [0.0], []
    temps, space = iter([90, 90, 90, 80, 74, 60]), iter([100, 100, 100, 5])

    def sleep(seconds):
        now[0] += seconds
    g = Guard(cfg, ".", log.append, temperature=lambda: next(temps), clock=lambda: now[0], sleep=sleep, free=lambda: next(space))
    g()                      # hot, but only just
    now[0] = 100
    g()                      # hot for under 3 minutes
    assert not any("PAUSED" in x for x in log)
    now[0] = 200
    g()                      # hot for over 3 minutes: waits through 90 and 80 until 74
    assert sum("PAUSED: GPU" in x for x in log) == 2 and now[0] == 320
    g()                      # cool, but the disk is nearly full: says so and goes on
    assert sum("WARNING: only 5.0 GB" in x for x in log) == 1 and now[0] == 320


def test_guard_carries_on_if_the_temperature_cannot_be_read():
    Guard(cfg, ".", lambda _: None, temperature=lambda: None, free=lambda: 100)()


def undamaged(found):
    n = len(found)
    return pd.concat([pd.DataFrame({"policy": p, "counting": "brain_oval", "rule": "voxel_fpr", "case": [f"c{i}" for i in range(n)],
                                    "lesion": 1, "size_bin": "small", "found_10": found}) for p in ("a_keep", "b_recalibrated")])


def test_noise_floor_limits():
    base = np.arange(100) < 50
    few, many, more = base.copy(), base.copy(), base.copy()
    few[[0, 99]] = ~few[[0, 99]]                       # 2 flips that cancel out
    many[:8], many[-8:] = False, True                  # 16 flips that cancel out: same rate, different lesions
    more[-6:] = True                                   # 6 points more found
    table, too_far = noise_floor({"a": undamaged(base), "b": undamaged(few), "c": undamaged(base)}, cfg)
    assert not too_far and table["flips"].max() == pytest.approx(0.02) and table["difference"].max() == 0
    assert len(table) == 2 * 3 * 2                     # policies, pairs, sizes present (all, small)
    for bad in (many, more):
        assert noise_floor({"a": undamaged(base), "b": undamaged(bad), "c": undamaged(base)}, cfg)[1]


@pytest.fixture
def rehearsal(tmp_path, monkeypatch):
    """The real runner with a stand-in model. The map is the image times a number that depends on the weights."""
    rng, shift = np.random.default_rng(0), {}
    small = copy.deepcopy(cfg)
    small["stage1"]["bootstrap"], small["stage2"]["chance_partners"] = 50, 3

    def group(n, masks=None, name="sub-"):
        return Cohort(rng.random((n, 128, 128)).astype(np.float32), [f"{name}{i:03d}" for i in range(n)], masks)
    masks = np.zeros((8, 128, 128), bool)
    masks[:, 40:50, 30:40] = True
    cohorts = {"calibration": group(12), "healthy_test": group(6, name="sub-9"), "lesion": group(8, masks, "sub-r001s")}

    def fake_maps(model, images, seed, batch, details, cache, guard):
        maps = (images * model.unet.weight.abs().sum().item() + shift.get(seed, 0) * rng.random(images.shape)).astype(np.float32)
        if shift.get("broken") and model.unet.weight.unique().numel() <= 7:
            maps[0, 0, 0] = np.nan
        flat = shift.get("flat") == len(images)
        return maps, {"x_rec_orig": np.full_like(images, 0.3) if flat else images * 0.9, "mask": np.ones_like(images)}
    monkeypatch.setattr(run_stage2, "anomaly_maps", fake_maps)
    monkeypatch.setattr(run_stage2, "OUT", tmp_path)
    model = torch.nn.Module()
    model.unet = torch.nn.Linear(40, 1)
    original = {k: v.detach().clone() for k, v in model.unet.state_dict().items()}
    oval, lines = run_stage2.model_brain_oval(cfg["atlas"], 128), []

    def go(block):
        return run_stage2.run_block(block, small, model, original, cohorts, oval, lines.append, None, {"internal_threshold": 0.1})
    return go, shift, lines, tmp_path


def test_block_1_continues_into_2b_and_saves_everything(rehearsal):
    go, shift, lines, out = rehearsal
    shift.update({1: 0.01, 2: 0.01})
    assert list(go("1")) == ["undamaged_seed0", "undamaged_seed1", "undamaged_seed2", "quantization_8", "quantization_3",
                             "quantization_6", "quantization_4"]
    assert "BLOCK 1 FINISHED" in lines[-1] and (out / "noise_floor.csv").exists()
    folder = out / "quantization_3"
    for name in ("damage_check", "thresholds", "healthy_signals", "healthy_signals_minus_undamaged", "lesions", "slices",
                 "summary_lesions", "summary_false_alarms"):
        assert len(pd.read_csv(folder / f"{name}.csv")), name
    kept, first = (pd.read_csv(out / n / "thresholds.csv").set_index(["policy", "counting", "rule"])["threshold"]
                   for n in ("quantization_3", "undamaged_seed0"))
    assert np.allclose(kept["a_keep"], first["a_keep"]) and not np.allclose(kept["b_recalibrated"], first["b_recalibrated"])
    z = np.load(folder / "lesion.npz")
    assert np.array_equal(np.unpackbits(z["flags__a_keep__brain_oval__voxel_fpr"], axis=-1).astype(bool), z["maps"] > kept[KEY])
    table = pd.read_csv(folder / "lesions.csv")
    assert (table["site"] == "r001").all()
    scaled = table[table["policy"] == "b_recalibrated"]  # this damage only rescales the map, so resetting undoes it
    before = pd.read_csv(out / "undamaged_seed0" / "lesions.csv").query("policy == 'b_recalibrated'")
    assert list(scaled["found_10"]) == list(before["found_10"])
    assert not list(out.rglob("*.pt"))                   # damaged weights are never saved


def test_block_1_warns_and_goes_on_when_undamaged_runs_disagree(rehearsal):
    go, shift, lines, out = rehearsal
    shift.update({1: 50, 2: 0.01})
    assert len(go("1")) == 7 and (out / "quantization_4" / "status.json").exists()
    assert any("WARNING: the noise-floor check did not pass" in x for x in lines) and "BLOCK 1 FINISHED" in lines[-1]


def test_finished_models_are_kept_until_they_are_removed(rehearsal):
    go, shift, lines, out = rehearsal
    go("2")
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    assert run_stage2.unfinished("2", cfg) == [] and len(run_stage2.unfinished("3", cfg)) == 4
    go("2")
    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before and sum("already finished" in x for x in lines) == 4
    record = read_manifest(out / "pruning_30")
    assert record["made_from"]["internal_threshold"] == 0.1 and "lesions.csv" in record["files"] and "undamaged_thresholds.json" in record["made_from"]["reference"]
    shutil.rmtree(out / "pruning_30")                                              # removed on purpose: only this one is made again
    (out / "pruning_50" / "lesions.csv").unlink()                                  # a file is gone, so the model no longer counts as finished
    assert run_stage2.unfinished("2", cfg) == ["pruning_30", "pruning_50"]
    go("2")
    after = {p: p.read_bytes() for p in out.rglob("*.csv")}
    assert all(after[p] == b for p, b in before.items() if p.suffix == ".csv")     # and it comes out the same


def test_a_model_that_stops_midway_is_not_finished(rehearsal, monkeypatch):
    go, _, _, out = rehearsal
    go("2")
    shutil.rmtree(out / "pruning_30")
    monkeypatch.setattr(run_stage2, "score", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        go("2")
    assert (out / "pruning_30" / "thresholds.csv").exists() and run_stage2.unfinished("2", cfg) == ["pruning_30"]


def test_an_old_marker_does_not_hide_a_crash_while_remaking(rehearsal, monkeypatch):
    go, _, _, out = rehearsal
    go("2")
    (out / "pruning_30" / "lesions.csv").unlink()                                  # one file is gone, the finish marker is still there

    def stops(folder, *a):
        (folder / "lesions.csv").write_text("half")                                # every listed file exists again, but this one is broken
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(run_stage2, "score", stops)
        with pytest.raises(KeyboardInterrupt):
            go("2")
    assert run_stage2.unfinished("2", cfg) == ["pruning_30"]
    go("2")
    assert run_stage2.unfinished("2", cfg) == [] and len(pd.read_csv(out / "pruning_30" / "lesions.csv")) > 1


def test_stage_1_drops_its_old_marker_before_it_starts(tmp_path, monkeypatch):
    stage1 = tmp_path / "stage1"
    stage1.mkdir()
    (stage1 / "manifest.json").write_text('{"files": {"false_alarms.csv": "x"}}')  # this listed file is missing
    (stage1 / "internal_thresholds.json").write_text("{}")
    monkeypatch.setattr(run_stage1, "OUT", None)
    monkeypatch.setattr(run_stage1, "load_model", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
    monkeypatch.setattr(sys, "argv", ["x", "--results", str(tmp_path)])
    with pytest.raises(KeyboardInterrupt):
        run_stage1.main()
    assert not (stage1 / "internal_thresholds.json").exists()


def test_a_crash_while_writing_the_marker_leaves_none(tmp_path, monkeypatch):
    monkeypatch.setattr(record.os, "replace", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        record.write_marker(tmp_path, "status.json", {"status": "ok"})
    assert not (tmp_path / "status.json").exists()


@pytest.mark.parametrize("module, args, words", [(run_stage1, [], "Stage 1 results already exist"), (run_stage2, ["--block", "2"], "Block 2 results already exist")])
def test_the_command_line_refuses_finished_results(tmp_path, monkeypatch, module, args, words):
    (tmp_path / "stage1").mkdir()
    (tmp_path / "stage1" / "internal_thresholds.json").write_text("{}")
    for name in ("undamaged_seed0", "pruning_10", "pruning_30", "pruning_50", "pruning_70"):
        (tmp_path / "stage2" / name).mkdir(parents=True)
        (tmp_path / "stage2" / name / "status.json").write_text("{}")
    monkeypatch.setattr(module, "load_model", lambda *a: pytest.fail("the model must not be loaded"))
    monkeypatch.setattr(module, "OUT", None), monkeypatch.setattr(run_stage2, "STAGE1", None)      # put back afterwards
    monkeypatch.setattr(sys, "argv", ["x", *args, "--results", str(tmp_path)])
    with pytest.raises(SystemExit, match=words):
        module.main()


def test_stage_2_says_when_stage_1_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(run_stage2, "OUT", None), monkeypatch.setattr(run_stage2, "STAGE1", None)
    monkeypatch.setattr(sys, "argv", ["x", "--block", "1", "--results", str(tmp_path)])
    with pytest.raises(SystemExit, match="Stage 1 is not finished"):
        run_stage2.main()


NOW = {"settings": "s1", "weights": "w1", "scans": "c1", "internal_threshold": 0.10595487058162689}


@pytest.fixture
def matched(tmp_path, monkeypatch):
    """Stage 1 and one finished pruning model that belong together, and the real command line up to where the model would be loaded."""
    stage1, model = tmp_path / "stage1", tmp_path / "stage2" / "pruning_10"
    stage1.mkdir(), model.mkdir(parents=True)
    record.write_manifest(stage1, {"settings": "s1", "weights": "w1", "scans": {"brain": "c1", "slice": "c2"}, "internal_thresholds": {"brain": NOW["internal_threshold"], "slice": 0.2}})
    record.write_marker(stage1, "internal_thresholds.json", {"brain": {"threshold": NOW["internal_threshold"]}, "slice": {"threshold": 0.2}})
    record.write_manifest(model, NOW)
    record.write_marker(model, "status.json", {"status": "ok"})
    for name, value in (("load_cohorts", (1, 2, 3, 4)), ("settings_code", "s1"), ("sha256", "w1"), ("scans_code", "c1")):
        monkeypatch.setattr(run_stage2, name, lambda *a, value=value: value)
    monkeypatch.setattr(run_stage2, "OUT", None), monkeypatch.setattr(run_stage2, "STAGE1", None)
    monkeypatch.setattr(run_stage2, "load_model", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))   # reached = the run went on
    monkeypatch.setattr(sys, "argv", ["x", "--block", "2", "--results", str(tmp_path)])

    def start(answer, terminal=True):
        asked = []

        def reply():
            asked.append(1)
            if answer is None:
                raise EOFError
            return answer
        monkeypatch.setattr("builtins.input", reply)
        for s in (sys.stdin, sys.stdout, sys.stderr):
            monkeypatch.setattr(s, "isatty", lambda: terminal, raising=False)
        before = sorted(tmp_path.rglob("*"))
        try:
            run_stage2.main()
        except KeyboardInterrupt:
            result = "went on"
        except SystemExit as e:
            result = str(e)
        assert sorted(tmp_path.rglob("*")) == before                               # nothing is written before the question is settled
        return result, len(asked)
    return tmp_path, start


def edit(path, change):
    content = json.loads(path.read_text())
    change(content)
    path.write_text(json.dumps(content))


def test_matching_stages_need_no_answer(matched):
    _, start = matched
    assert start("n") == ("went on", 0) and start(None, terminal=False) == ("went on", 0)


def test_a_mismatch_asks_once_and_only_yes_goes_on(matched, capsys):
    results, start = matched
    edit(results / "stage1" / "internal_thresholds.json", lambda c: c["brain"].update(threshold=0.11))
    for yes in ("y", "YES "):
        assert start(yes) == ("went on", 1)
    text = capsys.readouterr().out
    assert "Stage 1 does not match: internal threshold (recorded 0.10595487058162689, now 0.11, difference 0.00405)" in text
    assert "made with other internal threshold" in text and "pruning_10" in text and "Would you like to continue? [y/N]" in text
    for no in ("", "n", "sure"):
        result, asked = start(no)
        assert "Nothing was run" in result and asked == 1


def test_nobody_to_answer_stops_the_run(matched):
    results, start = matched
    edit(results / "stage2" / "pruning_10" / "manifest.json", lambda c: c["made_from"].update(scans="old"))
    result, asked = start("y", terminal=False)                                     # not a terminal: not even asked
    assert "Nobody can answer" in result and "scans (recorded 'old', now 'c1')" in result and asked == 0
    assert "Nobody can answer" in start(None)[0]                                   # the input ends without an answer


def test_a_last_digit_counts_as_a_difference():
    other = float(np.nextafter(NOW["internal_threshold"], 1))
    assert record.compare(NOW, json.loads(json.dumps(NOW))) == ([], [])
    assert len(record.compare(NOW, {**NOW, "internal_threshold": other})[0]) == 1


def test_no_record_is_not_a_pass(matched, capsys):
    results, start = matched
    edit(results / "stage1" / "manifest.json", lambda c: c["made_from"].pop("scans"))
    (results / "stage2" / "pruning_10" / "manifest.json").unlink()
    assert start("y") == ("went on", 1)
    text = capsys.readouterr().out
    assert "only partly checked: its record does not give the scans" in text and "NOT CHECKED, with no record of what they were made from: pruning_10" in text
    (results / "stage1" / "manifest.json").unlink()
    assert start("n")[1] == 1 and "Stage 1 was NOT CHECKED" in capsys.readouterr().out


def test_unfinished_or_damaged_results_stop_without_a_question(matched):
    results, start = matched
    marker, manifest, status = results / "stage1" / "internal_thresholds.json", results / "stage1" / "manifest.json", results / "stage2" / "pruning_10" / "status.json"
    good = {p: p.read_text() for p in (marker, manifest, status)}
    for path, text, words in ((marker, "", "damaged"), (marker, "{}", "no usable internal threshold"), (marker, '{"brain": {"threshold": NaN}}', "no usable internal threshold"),
                              (marker, '{"brain": {"threshold": "0.1"}}', "no usable internal threshold"), (manifest, '{"made', "damaged"), (manifest, "{}", "lists no files"), (status, "", "damaged")):
        path.write_text(text)
        result, asked = start("y")
        assert words in result and asked == 0, (path.name, text)
        path.write_text(good[path])
    marker.unlink()                                                                # the manifest alone does not make Stage 1 finished
    result, asked = start("y")
    assert "Stage 1 is not finished" in result and asked == 0


def test_warnings_are_logged_at_the_start_and_the_end_of_the_block(matched, monkeypatch):
    results, start = matched
    edit(results / "stage2" / "pruning_10" / "manifest.json", lambda c: c["made_from"].update(settings="old"))
    model = torch.nn.Module()
    model.unet = torch.nn.Linear(2, 1)
    monkeypatch.setattr(run_stage2, "load_model", lambda *a: model)
    monkeypatch.setattr(run_stage2, "run_block", lambda block, cfg, model, original, cohorts, oval, log, guard, inputs: log(f"ran: {inputs == NOW}, {model.masking_threshold}"))
    monkeypatch.setattr("builtins.input", lambda: "y")
    for s in (sys.stdin, sys.stdout):
        monkeypatch.setattr(s, "isatty", lambda: True, raising=False)
    run_stage2.main()
    lines = (results / "stage2" / "log.txt").read_text().splitlines()
    assert "WARNING: Finished Stage 2 models made with other settings" in lines[0] and "answered with yes" in lines[1]
    assert f"ran: True, {NOW['internal_threshold']}" in lines[2] and "from the start of this block: Finished" in lines[3] and len(lines) == 4


def test_endpoints_ignore_renamed_old_copies(rehearsal, tmp_path, monkeypatch):
    go, shift, _, out = rehearsal
    shift.update({1: 0.01, 2: 0.01})
    results = tmp_path / "results"
    monkeypatch.setattr(run_stage2, "OUT", results / "stage2")
    go("1")
    shutil.copytree(results / "stage2" / "quantization_8", results / "stage2" / "quantization_8_old")
    monkeypatch.setattr(sys, "argv", ["x", "--results", str(results)])
    check_stage2.main()
    assert set(pd.read_csv(results / "stage2" / "endpoints.csv")["model"]) == {f"quantization_{b}" for b in (8, 6, 4, 3)}


def test_failed_model_is_recorded_and_the_rest_still_run(rehearsal):
    go, shift, _, out = rehearsal
    shift.update({"broken": True, 1: 0.01, 2: 0.01})
    result = go("1")
    assert "failed" in result.values() and result["undamaged_seed0"] == "ok" and len(result) == 7
    name = next(k for k, v in result.items() if v == "failed")
    assert json.loads((out / name / "status.json").read_text())["status"] == "failed" and not (out / name / "lesions.csv").exists()


@pytest.mark.parametrize("seeds", [{}, {1: 0.01}])
def test_block_1_warns_when_undamaged_runs_are_identical(rehearsal, seeds):
    go, shift, lines, out = rehearsal
    shift.update(seeds)      # {}: all three runs the same; {1: ...}: seeds 0 and 2 still the same
    go("1")
    assert any("IDENTICAL" in x for x in lines) and any("did not pass" in x for x in lines) and "BLOCK 1 FINISHED" in lines[-1]


def test_collapse_is_judged_on_the_healthy_scans_and_still_scored(rehearsal):
    go, shift, _, out = rehearsal
    shift["flat"] = 6        # only the 6 healthy test scans are rebuilt as a flat grey image
    assert set(go("2").values()) == {"collapsed"} and (out / "pruning_70" / "summary_lesions.csv").exists()
    for folder in out.glob("*/"):
        shutil.rmtree(folder)
    shift["flat"] = 8        # only the lesion scans: does not count as collapsed
    assert set(go("2").values()) == {"ok"}


def test_block_4_runs_only_the_extra_models(rehearsal):
    go, _, lines, out = rehearsal
    go("2")
    before = {p: p.read_bytes() for p in out.rglob("*.csv")}
    result = go("4")
    assert len(result) == 10 and "undamaged_seed0" not in result and "BLOCK 4 FINISHED" in lines[-1]
    assert all(p.read_bytes() == b for p, b in before.items())     # nothing already finished is touched
    a, b = (pd.read_csv(out / n / "damage_check.csv")["change_over_std"][0] for n in ("noise_0.3_draw1", "noise_0.3_draw2"))
    assert a != b and (out / "pruning_40" / "summary_lesions.csv").exists()


def test_canary_signals_are_measured():
    assert len(cfg["canary"]["signals"]) == 5 and set(cfg["canary"]["signals"]) <= set(SIGNALS)


def test_relative_change_is_one_scale_for_every_damage_type():
    g = torch.Generator().manual_seed(0)
    w = {"a": torch.randn(16, 5000, generator=g), "bias": torch.randn(16)}
    assert relative_change(w, w) == 0 and relative_change(w, prune(w, 100)) == pytest.approx(1)
    assert relative_change(w, add_noise(w, 0.1, 0)) == pytest.approx(0.1, rel=0.02)
    assert 0 < relative_change(w, quantize(w, 8)) < relative_change(w, quantize(w, 3)) < 1


def test_every_output_has_what_the_analysis_needs(rehearsal):
    go, shift, _, out = rehearsal
    shift.update({1: 0.01, 2: 0.01})
    go("1")
    for model in ("undamaged_seed0", "undamaged_seed1", "quantization_3"):
        folder = out / model
        d = pd.read_csv(folder / "lesions.csv")
        assert {"case", "site", "size_px", "overlap", "found_10", "found_50", "reachable", "chance_10", "chance_50",
                "mirror_10", "mirror_50", "mirror_usable"} <= set(d)
        assert (d.groupby(["policy", "counting", "rule"])["case"].size() == 8).all() and d["overlap"].nunique() > 2
        thr = pd.read_csv(folder / "thresholds.csv")
        assert (thr["healthy_scans_used"] == 12).all() and set(thr.query("policy == 'a_keep'")["set_on_model"]) == {"undamaged_seed0"}
        assert set(thr.query("policy == 'b_recalibrated'")["set_on_model"]) == {model}
        size = json.loads((folder / "damage_check.json").read_text())["relative_change"]
        assert (size > 0) == (model == "quantization_3")
        for path in folder.glob("*.csv"):
            t = pd.read_csv(path)
            assert (t["model"] == model).all() and not {"commit", "uncommitted_code"} & set(t) and {"config_sha256", "sampling_seed", "level"} <= set(t), path
        for name in ("healthy_test", "lesion"):
            z = np.load(folder / f"{name}.npz")
            assert z["maps"].shape[1:] == (128, 128) and json.loads(str(z["provenance"]))["model"] == model
            assert (z["maps"][:, 0, 0] > 0).any()        # the corner is outside the oval: the maps are not cut to it
        assert json.loads((folder / "provenance.jsonl").read_text().splitlines()[0])["config"]["model"]["noise_level_recon"] == 200
