"""The figure script copies saved numbers and never changes them. Small made-up tables, no results needed."""
import json
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import make_figures as mf  # noqa: E402
from backup_results import FIGURE_FILES, sha256  # noqa: E402


def study(folder):
    """An undamaged model and two damaged ones; the second is not in the plan."""
    ends = []
    for name, kind, level, found in (("undamaged_seed0", "none", 0, 0.5), ("pruning_10", "pruning", 10, 0.4), ("pruning_20", "pruning", 20, 0.1)):
        (folder / name).mkdir(parents=True)
        rows = [{"overlap": o, "size": s, "lesions": 10, "found": found if o == 0.1 else 0.9, "found_low": 0.0, "found_high": 1.0, "policy": p, "counting": c, "rule": "voxel_fpr", "damage": kind, "level": level, "damage_seed": 0}
                for o in (0.1, 0.5) for s in ("all", "large") for p in (mf.A, mf.B) for c in ("brain_oval", "whole_image")]
        pd.DataFrame(rows).to_csv(folder / name / "summary_lesions.csv", index=False)
        pd.DataFrame([{"policy": p, "counting": "brain_oval", "rule": "voxel_fpr", "cohort": h, "pixels_flagged": v} for p in (mf.A, mf.B) for h, v in (("healthy_test", 0.01), ("lesion", 0.7))]
                     ).to_csv(folder / name / "summary_false_alarms.csv", index=False)
        if kind == "none":
            continue
        whats = [("E1", "change in lesions found", found - 0.5), ("E3", "lost", 0.5 - found), ("E3", "gained", 0.0)]
        ends += [{"endpoint": e, "policy": p, "size": s, "what": w, "value": v, "low": v - 0.01, "high": v + 0.01, "floor": 0.2, "beyond": abs(v) > 0.2, "model": name, "damage": kind,
                  "level": level, "status": "ok", "relative_change": level / 100} for e, w, v in whats for p in (mf.A, mf.B) for s in ("all", "large")]
        ends.append({"endpoint": "E2", "policy": mf.A, "size": "all", "what": "change in healthy pixels flagged", "value": 0.0, "low": 0.0, "high": 0.0, "floor": 0.1, "beyond": False,
                     "model": name, "damage": kind, "level": level, "status": "ok", "relative_change": level / 100})
    pd.DataFrame(ends).to_csv(folder / "endpoints.csv", index=False)


def test_numbers_are_the_main_result_in_percent(tmp_path):
    study(tmp_path)
    t = mf.load_models(tmp_path, {"pruning_10"}).query("size == 'all'").set_index("model")
    assert t["found_b"].tolist() == pytest.approx([50, 40, 10])  # not the 50% overlap rule, not another cohort
    assert t["healthy_flagged_a"].tolist() == pytest.approx([1, 1, 1])
    assert t["set"].tolist() == ["reference", "planned", "extension"]
    assert t.loc["pruning_20", "change_b"] == pytest.approx(-40) and t.loc["pruning_20", "lost_b"] == pytest.approx(40)
    assert not t.loc["pruning_10", "beyond_floor_b"] and t.loc["pruning_20", "beyond_floor_b"]


def test_draws_of_one_level_stand_side_by_side():
    t = pd.DataFrame([("m1", "noise", 0.1), ("m2", "noise", 0.3), ("m3", "noise", 0.3), ("m4", "noise", 0.3)], columns=["model", "damage", "level"]).assign(size="all")
    x = mf.places(t)
    assert x["m1"] == 0 and x["m3"] == pytest.approx(1) and x["m2"] < x["m3"] < x["m4"] < 1.5


def test_rank_correlation_joins_ties_split_by_rounding():
    assert mf.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1)
    assert mf.spearman([1, 2, 3], [0.3, 0.1 + 0.2, 0.5]) == mf.spearman([1, 2, 3], [0.3, 0.3, 0.5])


def test_figure_1_says_it_is_not_a_patient(tmp_path):
    mf.figure_1(tmp_path)
    assert mf.SCHEMATIC in pd.read_csv(tmp_path / "figure_1_how_it_works.csv")["source"].iloc[0]
    assert "Schematic, synthetic slice, not a patient scan" in mf.SCHEMATIC_CAPTION


TENSORS = {"conv_in.conv.weight": ("In", "Convolution"), "time_embed.0.weight": ("Time", "Time embedding"), "down_blocks.0.resnets.0.time_emb_proj.weight": ("Down 0", "Time embedding"),
           "down_blocks.1.downsampler.op.conv.weight": ("Down 1", "Down- or upsampling"), "middle_block.attention.to_q.weight": ("Middle", "Attention"),
           "up_blocks.2.resnets.0.skip_connection.conv.weight": ("Up 2", "Shortcut"), "out.2.conv.weight": ("Out", "Convolution")}


def extra_tables(folder, name, kind, level, a, b, healthy):
    """The per-layer and per-scan tables of one made-up model."""
    folder.mkdir(parents=True)
    pd.DataFrame([{"tensor": t, "weights": 10, "change_over_std": 0.1 * (i + 1), "model": name} for i, t in enumerate(TENSORS)]).to_csv(folder / "damage_check.csv", index=False)
    (folder / "damage_check.json").write_text(json.dumps({"change_over_std_median": 0.4}))
    pd.DataFrame([{"case": f"s{i}", **{s: 0.1 + 0.01 * i + 0.1 * j for j, s in enumerate(mf.SIGNALS)}, "model": name} for i in range(4)]).to_csv(folder / "healthy_signals.csv", index=False)


def whole_study(results, found_b, analysis="reproduction of the primary analysis", lesions=300):
    """Made-up Stage 2 and 3 tables. found_b gives the share found after recalibration of each planned model that differs from the undamaged 50%."""
    cfg, two, three = mf.load_config(), results / "stage2", results / "stage3"
    weight = {"quantization": lambda v: 60 / v, "pruning": lambda v: v / 2, "noise": lambda v: 100 * v}
    ends, points = [], []
    for kind, level, *_ in [("none", 0), *(r for runs in mf.substages(cfg).values() for r in runs if r[0] != "none")]:
        name = "undamaged_seed0" if kind == "none" else mf.model_name(kind, level, 0, 0)
        b = found_b.get(name, 0.5)
        a, healthy = (0.9, 0.4) if b < 0.1 else (b, 0.01)
        extra_tables(two / name, name, kind, level, a, b, healthy)
        sizes = {"all": lesions, "small": lesions - 60, "medium": 40, "large": 20}
        pd.DataFrame([{"overlap": o, "size": s, "lesions": n, "found": f * (1 if o == 0.1 else 0.5), **{f"minus_{c}{end}": f - 0.1 + d for c in ("chance", "mirror") for end, d in (("", 0), ("_low", -0.02), ("_high", 0.02))}, "found_low": max(f - 0.05, 0), "found_high": min(f + 0.05, 1), "policy": p, **mf.MAIN, "damage": kind, "level": level, "damage_seed": 0}
                      for o in (0.1, 0.5) for s, n in sizes.items() for p, f in ((mf.A, a), (mf.B, b))]).to_csv(two / name / "summary_lesions.csv", index=False)
        pd.DataFrame([{"policy": p, **mf.MAIN, "cohort": "healthy_test", "slices": 80.0, "pixels_flagged": v, "blobs_per_slice": 100 * v} for p, v in ((mf.A, healthy), (mf.B, 0.01))]).to_csv(two / name / "summary_false_alarms.csv", index=False)
        if kind == "none":
            (two / name / "lesions.csv").write_text("x")
            continue
        rest = {"model": name, "damage": kind, "level": level, "status": "ok", "relative_change": weight[kind](level) / 100}
        for p, f in ((mf.A, a), (mf.B, b)):
            for s in sizes:
                for e, what, v in (("E1", "change in lesions found", f - 0.5), ("E3", "lost", max(0.5 - f, 0)), ("E3", "gained", max(f - 0.5, 0))):
                    ends.append({"endpoint": e, "policy": p, "size": s, "what": what, "value": v, "low": v - 0.01, "high": v + 0.01, "floor": 0.03, "beyond": abs(v) > 0.03, **rest})
        ends.append({"endpoint": "E2", "policy": mf.A, "size": "all", "what": "change in healthy pixels flagged", "value": healthy - 0.01, "low": 0, "high": 0, "floor": 0.01, "beyond": healthy > 0.02, **rest})
        points.append({"model": name, "damage": kind, "level": level, "damage_seed": 0, "draws": 1, "above_chance": b > 0.05, "loss_b_all": 0.5 - b, **{f"signal_{s}": 0.001 + abs(0.5 - b) for s in mf.SIGNALS}})
    pd.DataFrame(ends).to_csv(two / "endpoints.csv", index=False)
    pd.DataFrame([{"endpoint": e, "policy": p, "size": "all", "floor": 0.03} for e in ("E1", "E2", "E3") for p in (mf.A, mf.B)]).to_csv(two / "endpoint_floor.csv", index=False)
    pd.DataFrame([{"policy": p, "run_1": f"undamaged_seed{i}", "run_2": f"undamaged_seed{j}", "size": s, "lesions": 100, "found_1": 0.5 + i / 100, "found_2": 0.5 + j / 100, "difference": (j - i) / 100, "flips": 0.13}
                  for p in (mf.A, mf.B) for i, j in ((0, 1), (0, 2), (1, 2)) for s in ("all", "small", "medium", "large")]).to_csv(two / "noise_floor.csv", index=False)
    for i, f in enumerate(("canary_primary", "canary_extension")):
        (three / f).mkdir(parents=True)
        pd.DataFrame(points).to_csv(three / f / ("levels.csv" if i else "models.csv"), index=False)
        pd.DataFrame(points).to_csv(three / f / "models.csv", index=False)
        pd.DataFrame([{"version": "all_models", "signal": s, "models": 12, "levels": 12, "correlation": 0.5, "low": 0.1, "high": 0.8, "within_noise": 0.6, "succeeds": j < 2 + i} for j, s in enumerate(mf.SIGNALS)]
                     ).to_csv(three / f / "verdict.csv", index=False)
        (three / f / "summary.json").write_text(json.dumps({"analysis": analysis}))


def draw(results, monkeypatch):
    monkeypatch.setattr(mf, "STAGE2", results / "stage2"), monkeypatch.setattr(mf, "STAGE3", results / "stage3")
    mf.main()
    return (results / "stage3" / "figures" / "overview.html").read_text(encoding="utf-8")


def test_captions_describe_the_new_results(tmp_path, monkeypatch):
    whole_study(tmp_path, {"pruning_50": 0.02, "pruning_70": 0.0, "quantization_3": 0.3, "pruning_10": 0.44})
    page = draw(tmp_path, monkeypatch)
    assert "share of the 300 lesions" in page and "240 small, 40 medium and 20 large" in page and "on 80 healthy scans" in page and "All 12 damaged models" in page
    assert "at these levels: 3 bits; pruning 10%, 50% and 70%." in page
    assert '"finds" 90% of lesions, but it also flags 40% of healthy brain' in page
    assert "2 of 5 signals met the success rule, in the extended analysis 3 of 5" in page and "2 in the primary, 2 in the extended analysis; grey zone" in page
    assert "10% pruning lost 6.0 points, more than the noise floor. On 0 of the 5 signals" in page
    assert "not a new confirmation" in page and "Confirmatory" not in page and "extension models" not in page and "corrected ones" not in page
    source = pd.read_csv(tmp_path / "stage3" / "figures" / "table_all_models.csv")["source"][0]
    assert source.startswith((tmp_path / "stage2").as_posix())                     # the folder that was read, not results/


def test_findings_that_are_not_there_are_not_stated(tmp_path, monkeypatch):
    whole_study(tmp_path, {"noise_0.3_draw0": 0.6}, analysis="primary, pre-registered")
    page = draw(tmp_path, monkeypatch)
    assert "no model found fewer lesions beyond the noise floor. More were found, beyond the noise floor, at: noise 0.3." in page
    assert "so the finds are not real detection" not in page and "found 50% of lesions and flagged 1% of healthy brain" in page
    assert "No two models of different damage kinds" in page and "than chance (" not in page and "within the noise floor. 4 bits" in page
    assert "Confirmatory for the 12 planned models" in page


def test_axes_grow_only_when_a_result_falls_outside():
    assert mf.limits((-5, 57), [0], [50]) == (-5, 57)
    low, high = mf.limits((-5, 57), [-20], [80])
    assert low < -20 and high > 80


NEW = ["figure_7_weight_change_by_layer", "figure_8_lesions_lost_and_gained", "figure_9_canary_scatter", "figure_10_detection_and_false_alarms", "figure_11_beyond_chance_and_mirror",
       "figure_12_overlap_rule", "figure_13_healthy_signals", "figure_14_noise_floor", "figure_15_false_regions"]


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """One made-up study, drawn once: (results folder, figures folder, overview page, checksums of the results before drawing)."""
    results = tmp_path_factory.mktemp("study")
    whole_study(results, {"quantization_4": 0.2, "pruning_10": 0.44})
    before = checksums(results)
    with pytest.MonkeyPatch.context() as m:
        page = draw(results, m)
    return results, results / "stage3" / "figures", page, before


def checksums(folder):
    return {p.relative_to(folder).as_posix(): sha256(p) for p in folder.rglob("*") if p.is_file() and "figures" not in p.parts}


def table(drawn, name):
    return pd.read_csv(drawn[1] / f"{name}.csv")


def test_new_figures_are_drawn_named_and_explained(drawn):
    results, out, page, before = drawn
    assert {p.name for p in out.iterdir()} == FIGURE_FILES                         # the backup accepts exactly these
    for i, name in enumerate(NEW, 7):
        assert (out / f"{name}.png").stat().st_size > 5000 and table(drawn, name)["source"].str.contains((results / "stage").as_posix()[:-5]).all()
        assert f"<h2>Figure {i}. " in page and f"{name}.png, {name}.csv" in page
    assert page.index("<h2>Figure 6.") < page.index("<h2>Figure 7.") < page.index("<h2>Figure 15.") < page.index("<h2>Table 1.") and "Fifteen figures" in page
    assert checksums(results) == before                                            # only the figures folder was written


def test_layers_are_sorted_into_parts_and_kinds(drawn):
    assert {t: mf.layer_group(t) for t in TENSORS} == TENSORS
    t = table(drawn, "figure_7_weight_change_by_layer")
    assert t["model"].unique().tolist() == ["quantization_4"]                      # 40% pruning and noise 0.17 are not in the 12 planned models
    assert t["change_over_std_percent"].tolist() == pytest.approx([10, 20, 30, 40, 50, 60, 70]) and "not a proven cause" in drawn[2]


def test_lost_and_gained_show_both_policies_and_both_references(drawn):
    t = table(drawn, "figure_8_lesions_lost_and_gained").set_index(["policy", "model", "what"])
    assert len(t) == 12 * 2 * 2 and t.loc[(mf.B, "quantization_4", "lost"), "percent_of_lesions"] == pytest.approx(30)
    assert t.loc[(mf.B, "quantization_4", "gained"), "percent_of_lesions"] == 0 and (t["noise_floor"] == 3).all()
    assert (t["stated_instability"] == 20.2).all() and t["stated_instability_origin"].str.contains("not from a saved table").all() and "not from a saved table" in drawn[2]


def test_scatter_stars_only_the_three_chosen_levels(drawn):
    t = table(drawn, "figure_9_canary_scatter").set_index("model")
    assert len(t) == 12 and set(t.index[t["exploratory_post_hoc_label"]]) == {"quantization_4", "pruning_10", "noise_0.3_draw0"}
    assert t.loc["quantization_4", "loss_b_points"] == pytest.approx(30) and "Starred labels: exploratory and post hoc" in drawn[2]


def test_other_new_figures_copy_the_right_rows(drawn):
    ten = table(drawn, "figure_10_detection_and_false_alarms").set_index(["policy", "model"])
    assert len(ten) == 26 and ten.loc[(mf.B, "quantization_4"), ["healthy_flagged", "found"]].tolist() == pytest.approx([1, 20])
    eleven = table(drawn, "figure_11_beyond_chance_and_mirror").set_index(["baseline", "model"])
    assert len(eleven) == 26 and eleven.loc[("mirror", "quantization_4"), ["found_minus_baseline", "interval_low", "interval_high"]].tolist() == pytest.approx([10, 8, 12])
    twelve = table(drawn, "figure_12_overlap_rule").set_index(["overlap_rule", "model"])["found_b"]
    assert len(twelve) == 26 and twelve[0.1, "quantization_4"] == pytest.approx(20) and twelve[0.5, "quantization_4"] == pytest.approx(10)
    assert len(table(drawn, "figure_13_healthy_signals")) == 13 * 4 and set(mf.SIGNALS) <= set(table(drawn, "figure_13_healthy_signals"))
    fourteen = table(drawn, "figure_14_noise_floor")
    assert len(fourteen) == 12 and set(fourteen["policy"]) == {mf.B} and fourteen["difference_percent"].max() == pytest.approx(2)
    assert "two runs differ by at most 2.0 points" in drawn[2] and "up to 13.0% of lesions" in drawn[2]
    fifteen = table(drawn, "figure_15_false_regions").set_index("model")["blobs_per_slice"]
    assert len(fifteen) == 13 and fifteen["quantization_4"] == pytest.approx(1)


def test_new_only_leaves_the_first_six_figures_alone(tmp_path, drawn, monkeypatch):
    results = tmp_path / "copy"
    shutil.copytree(drawn[0], results)
    out = results / "stage3" / "figures"
    monkeypatch.setattr(mf, "STAGE2", results / "stage2"), monkeypatch.setattr(mf, "STAGE3", results / "stage3")
    old_page = drawn[2][:drawn[2].index("<section><h2>Figure 7.")].replace("Fifteen figures", "Six figures") + drawn[2][drawn[2].index("<section><h2>Table 1."):]
    for name in NEW:
        (out / f"{name}.png").unlink(), (out / f"{name}.csv").unlink()
    kept = {p.name: sha256(p) for p in out.iterdir() if p.name != "overview.html"}
    (out / "overview.html").write_text(old_page, encoding="utf-8")
    for _ in range(2):                                                             # a second run replaces the sections, it does not add them again
        mf.main(new_only=True)
        assert (out / "overview.html").read_text(encoding="utf-8").count("<section>") == 16
    assert {n: sha256(out / n) for n in kept} == kept and len(kept) == 13


def test_new_only_needs_a_finished_set(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, "STAGE3", tmp_path)
    with pytest.raises(SystemExit, match="overview.html"):
        mf.main(new_only=True)
    with pytest.raises(ValueError, match="single place"):
        mf.add_to_overview("<p>no table here</p>", [])
