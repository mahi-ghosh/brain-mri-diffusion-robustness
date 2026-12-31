"""The canary analysis, on made-up numbers only."""
import copy
import itertools
import json
import sys

import numpy as np
import pandas as pd
import pytest
from scipy.stats import rankdata, spearmanr

from bmdr import canary
from bmdr.canary import (CHANGE, LOSS, Data, analyse, by_level, conservative, correlations, holm, join_ties, permutation_p, permutation_p_within, redraws, signal_values, spearman, target_values)
from bmdr.config import REPO_ROOT, load_config

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import run_canary  # noqa: E402
from bmdr.stage2 import extension_runs, model_name  # noqa: E402

cfg = load_config()
SIZES, NAMES = cfg["metrics"]["size_bin_names"], cfg["canary"]["signals"]
RULES = {**cfg["canary"], "permutations": 5000, "resamples": 200}
KINDS = ["quantization"] * 4 + ["pruning"] * 4 + ["noise"] * 4


def made_up(damage, signal_of=None, kinds=KINDS, scans=40, patients=150, seed=0, noise=0.02):
    """Models whose loss grows with `damage` (0 to 1). signal_of: the true signal of each model; by default it follows the damage."""
    rng, n = np.random.default_rng(seed), len(damage)
    truth = np.asarray(damage if signal_of is None else signal_of, float)
    change = truth[None, :, None] + noise * rng.normal(size=(scans, n, len(NAMES)))
    lesions = {s: rng.integers(1, 3, patients).astype(float) for s in SIZES}
    lesions["all"] = sum(lesions[s] for s in SIZES)
    luck, lost = {s: rng.random((patients, 1)) for s in SIZES}, {}
    for p in ("a_keep", "b_recalibrated"):
        for s in SIZES:
            lost[p, s] = (luck[s] < np.asarray(damage)[None]) * lesions[s][:, None]
        lost[p, "all"] = sum(lost[p, s] for s in SIZES)
    return Data([f"m{i}" for i in range(n)], list(kinds), ["ok"] * n, [True] * n, [f"level {i}" for i in range(n)], list(NAMES), change, lost, lesions)


GRADED = np.array([.05, .2, .45, .7, .1, .3, .6, .9, .02, .15, .35, .5])


def test_spearman_matches_scipy_with_ties_and_handles_constants():
    rng = np.random.default_rng(0)
    x, y = rng.integers(0, 5, (30, 12)), rng.integers(0, 5, (30, 12))
    assert np.allclose(spearman(x, y), [spearmanr(a, b)[0] for a, b in zip(x, y)])
    assert spearman([1, 2, 3], [1, 5, 9]) == pytest.approx(1) and np.isnan(spearman([1, 1, 1], [1, 2, 3])) and np.isnan(spearman([1, np.nan, 2], [1, 2, 3]))


def test_holm_by_hand():
    assert holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert holm([0.5, 0.9]) == [1, 1]


def test_permutation_p_matches_trying_every_order():
    signal, loss = np.array([1., 2, 3, 4, 5, 6]), np.array([2., 1, 3, 5, 4, 4])
    real = spearman(signal, loss)
    exact = np.mean([spearman(signal, loss[list(o)]) >= real - 1e-12 for o in itertools.permutations(range(6))])
    good, bad, flat = permutation_p(np.stack([signal, -signal, np.ones(6)], 1), loss, 20000, 0)
    assert good == pytest.approx(exact, abs=0.005) and bad > 0.95 and flat == 1     # one-sided: a reversed signal never passes
    assert permutation_p(np.arange(12.)[:, None], np.arange(12.), 999, 0) == [1 / 1000]


def test_signals_and_targets_by_hand():
    lesions = {"all": np.array([1., 3])}
    d = Data(["x", "y"], ["noise"] * 2, ["ok"] * 2, [True] * 2, ["a", "b"], ["s"], np.array([[[-1.], [2]], [[-3.], [-2]]]),
             {("b_recalibrated", "all"): np.array([[1, -1], [1, 0]]), ("a_keep", "all"): np.array([[0, -1], [0, -1]])}, lesions)
    one = np.ones((1, 2))
    assert signal_values(d, one)[0, :, 0].tolist() == [2, 0]                       # average first, then drop the sign
    assert target_values(d, LOSS, "all", one)[0].tolist() == [0.5, -0.25]          # found more = negative loss
    assert target_values(d, CHANGE, "all", one)[0].tolist() == [0, 0.5]            # sign ignored


def test_intervals_match_a_plain_loop_over_redrawn_people():
    d = made_up(GRADED, noise=0.5, scans=15, patients=30)
    rows = {(r["target"], r["size"], r["signal"]): r for r in correlations(d, SIZES, 60, 0)}
    assert len(rows) == 2 * 4 * 5
    healthy, atlas = redraws(15, 60, [0, 1]), redraws(30, 60, [0, 2])
    assert (healthy.sum(1) == 15).all() and healthy.max() > 1
    for target, policy in ((LOSS, "b_recalibrated"), (CHANGE, "a_keep")):
        drawn = []
        for h, a in zip(healthy.astype(int), atlas.astype(int)):
            people, scans = np.repeat(np.arange(30), a), np.repeat(np.arange(15), h)
            s = np.abs(d.change[scans, :, 2].mean(0))
            t = d.lost[policy, "small"][people].sum(0) / d.lesions["small"][people].sum()
            drawn.append(spearmanr(s, t if target == LOSS else np.abs(t))[0])
        r = rows[target, "small", NAMES[2]]
        assert [r["low"], r["high"]] == pytest.approx(np.percentile(drawn, [2.5, 97.5]))


def test_a_true_warning_signal_succeeds_and_a_random_one_does_not():
    _, judged, conclusion = analyse(made_up(GRADED), 0.02, SIZES, RULES)
    assert len(judged) == 5 and all(r["succeeds"] for r in judged) and conclusion["all_models"].startswith("5 of 5")
    assert "no model collapsed" in conclusion["without_collapsed"]
    wins = 0
    for seed in range(20):
        unrelated = np.random.default_rng(seed).permutation(12) / 12
        wins += any(r["succeeds"] for r in analyse(made_up(GRADED, unrelated, seed=seed), 0.02, SIZES, {**RULES, "permutations": 500})[1])
    assert wins <= 2


def test_each_part_of_the_success_rule_can_fail():
    d = made_up(GRADED)
    d.change[:, :, 0] = 1                                                          # the same for every model
    judged = {r["signal"]: r for r in analyse(d, 0.02, SIZES, RULES)[1]}
    assert np.isnan(judged[NAMES[0]]["correlation"]) and judged[NAMES[0]]["p"] == 1 and not judged[NAMES[0]]["succeeds"]
    assert judged[NAMES[1]]["succeeds"]
    # strong overall only because the damage types differ; inside each type the signal points the wrong way
    damage = np.array([.04, .03, .02, .01, .34, .33, .32, .31, .74, .73, .72, .71])
    wrong = np.array([1, 2, 3, 4, 11, 12, 13, 14, 21, 22, 23, 24]) / 24
    r = analyse(made_up(damage, wrong, patients=3000, noise=0.001), 0.02, SIZES, RULES)[1][0]
    assert r["strong_enough"] and r["p_small_enough"] and not r["same_direction"] and not r["succeeds"]


def test_cannot_be_tested_when_nothing_is_lost_or_too_few_models():
    _, judged, conclusion = analyse(made_up(GRADED), 0.99, SIZES, RULES)
    assert not judged and "cannot be tested" in conclusion["all_models"]
    _, judged, conclusion = analyse(made_up(GRADED[:7], kinds=KINDS[:7]), 0.02, SIZES, RULES)
    assert not judged and "only 7 levels" in conclusion["all_models"]


def test_versions_leave_out_the_right_models_and_only_planned_ones_are_judged():
    d = made_up(GRADED)
    d.status[7], d.above_chance[6], d.above_chance[7] = "collapsed", False, False
    rows, judged, conclusion = analyse(d, 0.02, SIZES, RULES)
    count = pd.DataFrame(rows).groupby("version")["models"].first().to_dict()
    assert count == {"all_models": 12, "without_collapsed": 11, "without_chance_level": 10}
    assert {r["version"] for r in judged} == {"all_models", "without_collapsed"} and "no verdict" in conclusion["without_chance_level"]


def test_shuffling_within_types_matches_trying_every_order():
    signal, loss, kinds = np.array([1., 2, 3, 9, 7, 8, 4]), np.array([2., 1, 3, 9, 7, 8, 6]), ["pruning"] * 3 + ["noise"] * 4
    orders = [[*a, *b] for a in itertools.permutations(range(3)) for b in itertools.permutations(range(3, 7))]
    exact = np.mean([spearman(signal, loss[o]) >= spearman(signal, loss) - 1e-12 for o in orders])
    p, flat = permutation_p_within(np.stack([signal, np.ones(7)], 1), loss, kinds, 20000, 0)
    assert len(orders) == 144 and p == pytest.approx(exact, abs=0.01) and flat == 1


def test_conservative_versions():
    """A signal that only tells the damage types apart passes a free shuffle but not one within types. Draws count as one level."""
    damage = np.array([.04, .03, .02, .01, .34, .33, .32, .31, .74, .73, .72, .71])
    d = made_up(damage, np.array([1, 2, 3, 4, 11, 12, 13, 14, 21, 22, 23, 24]) / 24, patients=3000, noise=0.001)
    _, judged, _ = analyse(d, 0.02, SIZES, RULES)
    _, stricter = conservative(d, judged, RULES)
    assert judged[0]["p"] < 0.01 and stricter[0]["p_shuffled_within_type"] > 0.9 and stricter[0]["types_positive"] == 0
    d = made_up(np.r_[GRADED, .8, .1], kinds=[*KINDS, "noise", "noise"], noise=0.5)
    d.level[12] = d.level[13] = d.level[11]
    d.change[:, :, 1], d.status[7], d.above_chance[6], d.above_chance[7] = 1, "collapsed", False, False
    before = copy.deepcopy(d)
    rows, judged, _ = analyse(d, 0.02, SIZES, RULES)
    within, stricter = conservative(d, judged, RULES)
    assert np.array_equal(d.change, before.change) and str(analyse(d, 0.02, SIZES, RULES)[:2]) == str((rows, judged))
    get = {(r["version"], r["signal"], r["damage"]): r for r in within}
    assert len(get) == 3 * 5 * 3 and len(stricter) == 10 and not any("succeeds" in r for r in stricter)
    for v, s in zip(judged, stricter):                                             # the same numbers the success rule uses
        mine = [get[v["version"], v["signal"], t]["correlation"] for t in ("quantization", "pruning", "noise")]
        assert mine == pytest.approx([v[f"within_{t}"] for t in ("quantization", "pruning", "noise")], nan_ok=True)
        assert s["types_positive"] == sum(m > 0 for m in mine) and s["all_three_types_positive"] == (s["types_positive"] == 3)
    assert get["all_models", NAMES[0], "noise"]["levels"] == 4                     # six noise models, four levels
    assert get["all_models", NAMES[1], "noise"]["resamples_without_a_correlation"] == 200      # a constant signal: every resample is counted
    short = get["without_chance_level", NAMES[0], "pruning"]
    assert short["levels"] == 2 and np.isnan(short["correlation"])
    drawn = []
    for h, a in zip(redraws(40, 200, [0, 1]), redraws(150, 200, [0, 2])):
        drawn.append(spearmanr(signal_values(d, h[None])[0, 4:8, 0], target_values(d, LOSS, "all", a[None])[0, 4:8])[0])
    r = get["all_models", NAMES[0], "pruning"]
    assert [r["low"], r["high"]] == pytest.approx(np.nanpercentile(drawn, [2.5, 97.5])) and r["resamples_without_a_correlation"] == np.isnan(drawn).sum()


def test_draws_of_one_level_are_averaged_into_one_point():
    """Three draws at the last level must give the same answer as one model that already holds their averages."""
    d = made_up(np.r_[GRADED, .8, .1], kinds=[*KINDS, "noise", "noise"], noise=0.5)
    d.change[:, 12] *= -1                                                          # opposite direction: sizes are averaged, so nothing cancels
    d.level[12] = d.level[13] = d.level[11]
    s, t = signal_values(d, np.ones((1, 40)))[0], target_values(d, LOSS, "all", np.ones((1, 150)))[0]
    points = by_level(d, target_values(d, LOSS, "all", np.ones((1, 150))))[0]
    assert len(points) == 12 and points[:11] == pytest.approx(t[:11]) and points[11] == pytest.approx(t[11:].mean())
    rows, judged, _ = analyse(d, 0.02, SIZES, RULES)
    r = next(r for r in rows if r["version"] == "all_models" and r["target"] == LOSS and r["size"] == "all" and r["signal"] == NAMES[0])
    x = np.r_[s[:11, 0], s[11:, 0].mean()]
    assert (r["models"], r["levels"]) == (14, 12) and r["correlation"] == pytest.approx(spearmanr(x, points)[0])
    main = judged[0]
    assert main["p"] == permutation_p(x[:, None], points, RULES["permutations"], RULES["seed"])[0]     # 12 points are shuffled, not 14 models
    assert main["within_noise"] == pytest.approx(spearmanr(x[8:], points[8:])[0])
    # intervals: the same redrawn people for every draw, and the average taken inside each resample
    healthy, atlas = redraws(40, 200, [0, 1]), redraws(150, 200, [0, 2])
    drawn = []
    for h, a in zip(healthy, atlas):
        one, two = signal_values(d, h[None])[0, :, 0], target_values(d, LOSS, "all", a[None])[0]
        drawn.append(spearmanr(np.r_[one[:11], one[11:].mean()], np.r_[two[:11], two[11:].mean()])[0])
    assert [r["low"], r["high"]] == pytest.approx(np.percentile(drawn, [2.5, 97.5]))
    d.status[12] = "collapsed"                                                     # one draw left out: the level keeps the other two
    rows = [r for r in analyse(d, 0.02, SIZES, RULES)[0] if r["version"] == "without_collapsed"]
    assert {(r["models"], r["levels"]) for r in rows} == {(13, 12)}


def test_join_ties_by_hand():
    a = 0.0625 + 5e-13                                                             # on a boundary of rounding to 12 decimals
    x, y = np.nextafter(a, 0), np.nextafter(a, 1)
    assert np.round(x, 12) != np.round(y, 12)                                      # rounding would separate these two
    out = join_ties(np.array([[y, 0.3, x, 0.1 + 0.2, np.nan, np.nan, 0.3 + 1e-9]]))[0]
    assert out[0] == out[2] == x and out[1] == out[3] == 0.3 and np.isnan(out[4:6]).all() and out[6] == 0.3 + 1e-9
    rng = np.random.default_rng(0)
    for shape in ((50, 20), (50, 20, 5)):
        v = rng.random(shape)
        assert np.array_equal(join_ties(v), v)                                     # no near-equal values: nothing changes, not even the last digit


def test_no_correlation_is_almost_zero():
    """'Interval above 0' and 'positive within a type' compare with exactly 0, so a true zero must not come out as 1e-17."""
    zeros = 0
    for n in (3, 4, 5, 6, 7):
        for x in ([*range(n)], [0, 0, *range(1, n - 1)], [0, 1, 1, *range(2, n - 1)]):
            r = spearman(np.arange(n), np.array(list(itertools.permutations(x))))
            assert (r[np.abs(r) < 1e-9] == 0).all()
            zeros += (r == 0).sum()
    assert zeros > 100


def shares(damage, kinds, seed=0, pixels=4978, patients=150, scans=40):
    """Signals that are shares of whole pixels, as flagged_share and mask_share are, with many true ties. Also returns the pixel counts."""
    d, rng = made_up(damage, kinds=kinds, patients=patients, scans=scans, seed=seed), np.random.default_rng([seed, 9])
    before = rng.integers(500, 900, (scans, 1, len(NAMES)))
    counts = rng.integers(0, 3, d.change.shape) + (np.asarray(damage) * 4).astype(int)[None, :, None]
    d.change[:] = (before + counts) / pixels - before / pixels
    return d, counts


def test_equal_levels_share_a_rank_in_the_extended_layout():
    """22 models, 20 levels: the ranks used for every resample must be those of exact whole-number counts."""
    kinds = ["quantization"] * 6 + ["pruning"] * 7 + ["noise"] * 9
    d, counts = shares(np.r_[np.linspace(.02, .5, 6), np.linspace(.05, .9, 7), np.linspace(.01, .4, 9)], kinds, scans=10, patients=40)
    d.level[20] = d.level[21] = d.level[19]
    healthy, atlas = redraws(10, 500, [0, 1]).astype(int), redraws(40, 500, [0, 2]).astype(int)
    exact = lambda whole: np.concatenate([3 * whole[:, :19], whole[:, 19:].sum(1, keepdims=True)], 1)
    ranks = lambda v: rankdata(v, axis=1)
    whole = np.abs(np.tensordot(healthy, counts, 1))
    assert np.array_equal(ranks(by_level(d, signal_values(d, healthy.astype(float)))), ranks(exact(whole)))
    for target, policy in ((LOSS, "b_recalibrated"), (CHANGE, "a_keep")):
        gone = atlas @ d.lost[policy, "small"].astype(int)
        real = by_level(d, target_values(d, target, "small", atlas.astype(float)))
        assert np.array_equal(ranks(real), ranks(exact(gone if target == LOSS else np.abs(gone))))
    names = np.array(d.level)                                                      # without joining, the same check fails
    plain = np.stack([signal_values(d, healthy.astype(float))[:, names == n].mean(1) for n in dict.fromkeys(d.level)], 1)
    assert not np.array_equal(ranks(plain), ranks(exact(whole)))


def test_three_copies_of_one_draw_change_nothing():
    d, _ = shares(GRADED, KINDS, patients=30, scans=10)                            # few people, so many true ties
    i = [*range(12), 11, 11]
    three = Data([f"m{k}" for k in range(14)], [KINDS[k] for k in i], ["ok"] * 14, [True] * 14, [d.level[k] for k in i], d.signals,
                 d.change[:, i], {k: v[:, i] for k, v in d.lost.items()}, d.lesions)
    for x in (d, three):
        x.status[7] = "collapsed"

    def results(x):
        rows, judged, conclusion = analyse(x, 0.02, SIZES, RULES)
        out = [pd.DataFrame(t).drop(columns="models", errors="ignore") for t in (rows, judged, *conservative(x, judged, RULES))]
        return out, conclusion

    (one, end_one), (many, end_many) = results(d), results(three)
    assert end_one == end_many
    for a, b in zip(one, many):
        pd.testing.assert_frame_equal(a, b, check_exact=True)


def test_a_signal_equal_for_all_levels_up_to_rounding_has_no_correlation():
    d = made_up(GRADED)
    d.change[:, :, 0] = 0.3
    d.change[:, ::2, 0] = 0.1 + 0.2                                                # the same number, but not to the computer
    judged = analyse(d, 0.02, SIZES, RULES)[1]
    assert np.isnan(judged[0]["correlation"]) and judged[0]["p"] == 1 and not judged[0]["succeeds"] and judged[1]["succeeds"]


def test_joining_changes_nothing_when_there_are_no_near_ties(folder, monkeypatch):
    """The primary result files, byte for byte, with and without the fix of entry 15."""
    path, small, names, _ = folder
    run_canary.run(names, small, path, path / "new" / "canary_primary", False)
    monkeypatch.setattr(canary, "join_ties", lambda v: v)
    run_canary.run(names, small, path, path / "old" / "canary_primary", False)
    files = sorted(p.name for p in (path / "new" / "canary_primary").glob("*.csv"))
    assert len(files) == 5
    for f in files:
        assert (path / "new" / "canary_primary" / f).read_bytes() == (path / "old" / "canary_primary" / f).read_bytes()


@pytest.fixture
def folder(tmp_path):
    """Made-up result folders with the real file layout: the reference, the 12 planned models and the 10 extra models of block 4."""
    rng, small = np.random.default_rng(1), copy.deepcopy(cfg)
    small["canary"].update(permutations=500, resamples=50)
    cases, scans = [f"sub-r001s{i:03d}" for i in range(40)], [f"sub-{i}" for i in range(10)]
    keys = [{"policy": p, "counting": c, "rule": "voxel_fpr"} for p in ("a_keep", "b_recalibrated") for c in ("brain_oval", "whole_image")]
    before = pd.DataFrame([{**k, "case": c, "lesion": j + 1, "size_px": 50, "size_bin": SIZES[(i + j) % 3], "found_10": True}
                           for k in keys for i, c in enumerate(cases) for j in range(1 + i % 3)])
    slices = pd.DataFrame([{**k, "cohort": "healthy_test", "case": c, "false_px": 5, "healthy_px": 500} for k in keys for c in scans])
    names = run_canary.planned(small)
    extra = [model_name(*r) for r in extension_runs(load_config(REPO_ROOT / "configs" / "block4.yaml"), small)]
    for name, damage in zip(["undamaged_seed0", *names, *extra], [0, *GRADED, *np.linspace(0.05, 0.9, 10)]):
        out, after = tmp_path / name, before.copy()
        out.mkdir()
        after["found_10"] = rng.random(len(after)) >= damage
        main = after[after["counting"] == "brain_oval"]
        groups = [(p, s, g if s == "all" else g[g["size_bin"] == s]) for p, g in main.groupby("policy") for s in ("all", *SIZES)]
        pd.DataFrame([{"policy": p, "counting": "brain_oval", "rule": "voxel_fpr", "overlap": o, "size": s, "loss": 1 - g["found_10"].mean(),
                       "minus_chance_low": 0.5 - damage} for p, s, g in groups for o in (0.1, 0.5)]).to_csv(out / "summary_lesions.csv", index=False)
        after.sample(frac=1, random_state=0).to_csv(out / "lesions.csv", index=False)   # row order must not matter
        slices.to_csv(out / "slices.csv", index=False)
        pd.DataFrame({"case": scans, **{s: damage + 0.01 * rng.normal(size=10) for s in NAMES}}).to_csv(
            out / "healthy_signals_minus_undamaged.csv", index=False)
        kind = name.split("_")[0]
        (out / "status.json").write_text(json.dumps({"model": name, "damage": kind, "level": float(name.split("_")[1]) if kind != "undamaged" else 0,
                                                     "damage_seed": 0,
                                                     "status": "collapsed" if name == "pruning_70" else "ok",
                                                     "config_sha256": run_canary.fingerprint(small)}))
    pd.DataFrame([{"endpoint": "E1", "policy": "b_recalibrated", "size": "all", "floor": 0.0143}]).to_csv(tmp_path / "endpoint_floor.csv", index=False)
    return tmp_path, small, names, extra


def test_the_primary_run_uses_only_the_12_planned_models_and_repeats_exactly(folder):
    path, small, names, _ = folder
    target = path / "out" / "canary_primary"
    assert len(names) == 12 and "noise_0.3_draw1" not in names
    run_canary.run(names, small, path, target, False)
    models, verdict = pd.read_csv(target / "models.csv"), pd.read_csv(target / "verdict.csv")
    assert list(models["model"]) == names and len(verdict) == 10 and len(pd.read_csv(target / "correlations.csv")) == 120
    assert len(pd.read_csv(target / "within_type.csv")) == 45 and "no verdict" in pd.read_csv(target / "conservative.csv")["analysis"][0]
    saved = pd.read_csv(path / "pruning_30" / "lesions.csv").query("policy == 'b_recalibrated' and counting == 'brain_oval'")
    assert models.set_index("model")["loss_b_all"]["pruning_30"] == pytest.approx(1 - saved["found_10"].mean())
    summary = json.loads((target / "summary.json").read_text())
    assert summary["collapsed"] == ["pruning_70"] and summary["analysis"].startswith("reproduction") and len(summary["inputs"]) == 63
    first = {p.name: p.read_bytes() for p in target.glob("*.csv")}
    run_canary.run(names, small, path, target, False)                              # no lock: the same inputs give the same files
    assert {p.name: p.read_bytes() for p in target.glob("*.csv")} == first and len(first) == 5


def test_a_crash_keeps_the_earlier_output_and_needs_no_explanation(folder, monkeypatch):
    path, small, names, _ = folder
    target = path / "out" / "canary_primary"
    run_canary.run(names, small, path, target, False)
    before, real = {p.name: p.read_bytes() for p in target.iterdir()}, pd.DataFrame.to_csv

    def breaks(self, file, **k):                                                   # stops while saving, after models.csv
        if str(file).endswith("correlations.csv"):
            raise OSError("disk full")
        return real(self, file, **k)

    monkeypatch.setattr(pd.DataFrame, "to_csv", breaks)
    with pytest.raises(OSError):
        run_canary.run(names, small, path, target, False)
    monkeypatch.undo()
    assert {p.name: p.read_bytes() for p in target.iterdir()} == before
    run_canary.run(names, small, path, target, False)
    assert sorted(p.name for p in target.parent.iterdir()) == ["canary_primary"]    # nothing half-finished is left


def test_results_of_the_original_study_are_never_replaced(folder):
    path, small, names, _ = folder
    target = path / "out" / "canary_primary"
    target.mkdir(parents=True)
    for text in ('{"analysis": "primary, pre-registered"}', None):                 # an original, and a folder that cannot be recognised
        (target / "summary.json").write_text(text) if text else (target / "summary.json").unlink()
        (target / "models.csv").write_text("original")
        with pytest.raises(SystemExit, match="original"):
            run_canary.run(names, small, path, target, False)
        assert (target / "models.csv").read_text() == "original"


def test_missing_inputs_are_named_before_anything_starts(folder, monkeypatch):
    path, small, names, extra = folder
    monkeypatch.setattr(run_canary, "calculate", lambda *a: pytest.fail("the analysis must not start"))
    (path / "endpoint_floor.csv").unlink()
    with pytest.raises(SystemExit, match="endpoint_floor"):
        run_canary.run(names, small, path, path / "out" / "canary_primary", False)
    (path / extra[0] / "status.json").unlink()
    assert run_canary.missing_files(names + extra, small, path) == ["endpoint_floor.csv", f"{extra[0]}/status.json"]
    assert not (path / "out").exists()


def test_the_command_line_needs_no_git_no_approval_and_no_primary_first(folder, monkeypatch, capsys):
    path, small, *_ = folder
    results, load = path / "results", run_canary.load_config
    results.mkdir()
    for p in [p for p in path.iterdir() if p != results]:
        (results / "stage2").mkdir(exist_ok=True)
        p.rename(results / "stage2" / p.name)
    monkeypatch.setenv("PATH", "")                                                 # as if git were not installed
    monkeypatch.setattr(run_canary, "load_config", lambda *a: load(*a) if a else small)
    for name in ("STAGE2", "OUT"):
        monkeypatch.setattr(run_canary, name, None)                                # put back afterwards
    for what in ("--check", "--extension", "--primary"):
        monkeypatch.setattr(sys, "argv", ["run_canary.py", what, "--results", str(results)])
        run_canary.main()
    assert sorted(p.name for p in (results / "stage3").iterdir()) == ["canary_extension", "canary_primary"]
    assert "signals succeed" in capsys.readouterr().out


def test_the_extended_run_has_22_models_20_levels_and_says_what_it_is(folder):
    path, small, names, extra = folder
    target = path / "out" / "canary_extension"
    run_canary.run(names + extra, small, path, target, True)
    models, points, verdict = (pd.read_csv(target / f"{n}.csv") for n in ("models", "levels", "verdict"))
    assert len(models) == 22 and len(points) == 20 and points["damage"].value_counts().to_dict() == {"pruning": 7, "noise": 7, "quantization": 6}
    three = models[models["model"].isin(["noise_0.3_draw0", "noise_0.3_draw1", "noise_0.3_draw2"])]
    row = points[(points["damage"] == "noise") & (points["level"] == 0.3)].iloc[0]
    assert len(three) == 3 == row["draws"] and row["loss_b_all"] == pytest.approx(three["loss_b_all"].mean())
    assert (points["draws"] == 1).sum() == 19
    main = verdict[verdict["version"] == "all_models"]
    assert len(main) == 5 and (main["levels"] == 20).all() and {"p", "p_holm", "succeeds"} <= set(main)
    summary = json.loads((target / "summary.json").read_text())
    assert "not a second confirmation" in summary["analysis"] and (verdict["analysis"] == summary["analysis"]).all()


def test_inputs_that_do_not_fit_are_refused(folder, capsys):
    path, small, names, _ = folder
    status = path / names[0] / "status.json"
    good = status.read_text()
    status.write_text(json.dumps({**json.loads(good), "config_sha256": "other"}))
    assert len(run_canary.load(names, small, path)[0].models) == 12 and "other settings" in capsys.readouterr().out    # only a warning
    status.write_text(json.dumps({**json.loads(good), "model": "another"}))
    with pytest.raises(ValueError, match="another"):
        run_canary.load(names, small, path)
    status.write_text(json.dumps({**json.loads(good), "status": "failed"}))
    data, _, failed = run_canary.load(names, small, path)
    assert failed == [names[0]] and len(data.models) == 11
    status.write_text(good)
    lesions = pd.read_csv(path / names[1] / "lesions.csv")
    used = lesions.index[(lesions["counting"] == "brain_oval") & (lesions["policy"] == "b_recalibrated")]
    lesions.drop(used[0]).to_csv(path / names[1] / "lesions.csv", index=False)
    with pytest.raises(ValueError, match="same lesions"):
        run_canary.load(names, small, path)
