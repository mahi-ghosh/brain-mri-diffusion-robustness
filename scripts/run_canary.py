"""The canary analysis (docs/DECISIONS.md, entries 4 F, 7 to 9, 12, 15 and 19). CPU only, a few seconds. Can be repeated.

    python scripts/run_canary.py --check        only checks that the input files are complete and consistent; shows no signal, loss or correlation
    python scripts/run_canary.py --primary      the 12 planned models
    python scripts/run_canary.py --extension    planned and extra models together, after block 4: same rule, noise 0.3 draws averaged

Same calculation, random seeds and success rule as the original study, with the rounding fix of entry 15. A new run is a reproduction of that study,
not a second confirmation. With identical Stage 2 results it gives the numbers of canary_primary_correction and canary_extension.

Reads stage2/ and writes stage3/ in the results folder (default results/rerun/, ignored by git). A repeat replaces its own earlier output once the new
one is complete. It never replaces the results of the original study.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.canary import CHANGE, LOSS, Data, analyse, conservative, signal_values, target_values  # noqa: E402
from bmdr.config import REPO_ROOT, RESULTS, add_results_option, load_config  # noqa: E402
from bmdr.endpoints import POLICIES, main_rows, paired_false_alarms  # noqa: E402
from bmdr.record import sha256  # noqa: E402
from bmdr.stage2 import extension_runs, model_name, substages  # noqa: E402

PRIMARY = "reproduction of the primary analysis (12 planned models)"
EXTENDED = "reproduction of the extended analysis: pre-declared after seeing blocks 1 to 3; not a second confirmation, and it does not change the primary result"
STAGE2, OUT = RESULTS / "stage2", RESULTS / "stage3"
FILES = ("status.json", "healthy_signals_minus_undamaged.csv", "lesions.csv", "slices.csv", "summary_lesions.csv")


def fingerprint(cfg):
    return hashlib.sha256(yaml.safe_dump(cfg, sort_keys=False).encode()).hexdigest()[:16]


def planned(cfg):
    """The 12 models of blocks 1 to 3, by name. Never found by looking in the folder, so block 4 cannot slip in."""
    parts = substages(cfg)
    return [model_name(*r) for p in ("2b", "2c", "2d") for r in parts[p]]


def load(names, cfg, folder):
    """Returns (Data, table with one row per model, names of failed models). Stops if anything does not fit together."""
    sizes, reference = cfg["metrics"]["size_bin_names"], model_name("none", 0, 0, cfg["seeds"]["inference"][0])
    status = {n: json.loads((folder / n / "status.json").read_text()) for n in names}
    for n, s in status.items():
        if s["model"] != n:
            raise ValueError(f"the folder {n} holds the results of {s['model']}")
    other = [n for n, s in status.items() if s["config_sha256"] != fingerprint(cfg)]
    if other:
        print(f"WARNING: made with other settings than the current config file: {other}")
    failed = [n for n in names if status[n]["status"] == "failed"]
    names = [n for n in names if n not in failed]
    before, before_slices = (pd.read_csv(folder / reference / f) for f in ("lesions.csv", "slices.csv"))
    key, cases = ["case", "lesion"], sorted(before["case"].unique())
    base = {p: main_rows(before, p).set_index(key).sort_index() for p in POLICIES}
    index = base[POLICIES[0]].index
    who = pd.Categorical(index.get_level_values("case"), categories=cases).codes
    group = {s: np.ones(len(index), bool) if s == "all" else (base[POLICIES[0]]["size_bin"] == s).to_numpy() for s in ("all", *sizes)}
    count = lambda values, s: np.bincount(who[group[s]], weights=values[group[s]], minlength=len(cases))
    change, lost, info, scans = [], {(p, s): [] for p in POLICIES for s in group}, [], None
    for n in names:
        d = pd.read_csv(folder / n / "healthy_signals_minus_undamaged.csv").set_index("case").sort_index()
        scans = d.index if scans is None else scans
        after, summary = pd.read_csv(folder / n / "lesions.csv"), pd.read_csv(folder / n / "summary_lesions.csv")
        if not d.index.equals(scans) or not d.index.is_unique:
            raise ValueError(f"{n} was not measured on the same healthy scans")
        change.append(d[cfg["canary"]["signals"]].to_numpy())
        if not np.isfinite(change[-1]).all():
            raise ValueError(f"{n} has a signal that is not a number")
        s10 = summary[summary["overlap"] == cfg["stage2"]["overlaps"][0]]
        for p in POLICIES:
            a = main_rows(after, p).set_index(key).sort_index()
            if not a.index.equals(index) or not a["size_px"].equals(base[p]["size_px"]):
                raise ValueError(f"{n} was not scored on the same lesions")
            gone = base[p]["found_10"].to_numpy(int) - a["found_10"].to_numpy(int)
            saved = main_rows(s10, p).set_index("size")["loss"]
            for s in group:
                lost[p, s].append(count(gone, s))
                if abs(gone[group[s]].mean() - saved[s]) > 1e-9:
                    raise ValueError(f"{n}: the loss does not match the one saved by the run")
        _, x, y = paired_false_alarms(before_slices, pd.read_csv(folder / n / "slices.csv"))
        row = main_rows(s10, "b_recalibrated").set_index("size").loc["all"]
        info.append({"model": n, "damage": status[n]["damage"], "level": status[n]["level"], "damage_seed": status[n]["damage_seed"],
                     "status": status[n]["status"], "minus_chance_low": row["minus_chance_low"], "above_chance": bool(row["minus_chance_low"] > 0),
                     "healthy_flagged_undamaged_a": x.mean(), "healthy_flagged_a": y.mean()})
    table = pd.DataFrame(info)
    data = Data(names, list(table["damage"]), list(table["status"]), list(table["above_chance"]),
                [f"{d} {float(x):g}" for d, x in zip(table["damage"], table["level"])], list(cfg["canary"]["signals"]), np.stack(change, 1),
                {k: np.stack(v, 1) for k, v in lost.items()}, {s: count(np.ones(len(index)), s) for s in group})
    return data, table, failed


def describe(data, table, sizes):
    """Add each model's signals, losses and signed changes to the table."""
    ones = lambda n: np.ones((1, n))
    s = signal_values(data, ones(len(data.change)))[0]
    table = table.assign(**{f"signal_{n}": s[:, k] for k, n in enumerate(data.signals)})
    for size in ("all", *sizes):
        patients = ones(len(data.lesions["all"]))
        table[f"{LOSS}_{size}"] = target_values(data, LOSS, size, patients)[0]
        table[f"signed_change_a_{size}"] = -(data.lost["a_keep", size].sum(0) / data.lesions[size].sum())
        table[f"{CHANGE}_{size}"] = target_values(data, CHANGE, size, patients)[0]
    return table


def levels(table):
    """One row per level: the average of its models' numbers. These are the points of the extended analysis (version all_models)."""
    numbers = [c for c in table if c.startswith(("signal_", LOSS, "signed_change_a", CHANGE))]
    groups = table.groupby(["damage", "level"], sort=False)
    return groups[numbers].mean().assign(draws=groups.size()).reset_index()


def missing_files(names, cfg, folder):
    """Everything the analysis reads but cannot find, so it is known before anything starts."""
    reference = model_name("none", 0, 0, cfg["seeds"]["inference"][0])
    wanted = [folder / "endpoint_floor.csv", *(folder / reference / f for f in ("lesions.csv", "slices.csv"))]
    for n in names:
        status = folder / n / "status.json"
        failed = status.exists() and json.loads(status.read_text())["status"] == "failed"  # a failed model has no tables, and is left out
        wanted += [status] if failed else [folder / n / f for f in FILES]
    return [p.relative_to(folder).as_posix() for p in wanted if not p.exists()]


def is_original(target):
    """Results of the original study: made before reproductions were labelled."""
    summary = target / "summary.json"
    return target.exists() and not (summary.exists() and json.loads(summary.read_text())["analysis"].startswith("reproduction"))


def run(names, cfg, folder, target, extension):
    """Work out everything in a separate folder, then put it in place. A crash leaves the earlier output as it was."""
    if is_original(target):
        raise SystemExit(f"{target} was not made by this version of the script, so it may be the original study's result. Nothing was run.\n"
                         "Use another results folder (--results), or remove or rename that folder.")
    missing = missing_files(names, cfg, folder)
    if missing:
        raise SystemExit(f"{len(missing)} input files are missing in {folder}, e.g. {missing[:3]}. Finish Stage 2 and run scripts/check_stage2.py first.")
    new = target.with_name(target.name + "_unfinished")
    if new.exists():
        shutil.rmtree(new)  # left by a crash
    conclusion = calculate(names, cfg, folder, new, extension)
    if target.exists():
        shutil.rmtree(target)
    os.replace(new, target)
    return conclusion


def calculate(names, cfg, folder, target, extension):
    data, table, failed = load(names, cfg, folder)
    limits = pd.read_csv(folder / "endpoint_floor.csv").set_index(["endpoint", "policy", "size"])["floor"]
    floor, sizes = float(limits["E1", "b_recalibrated", "all"]), cfg["metrics"]["size_bin_names"]
    label = EXTENDED if extension else PRIMARY
    rows, judged, conclusion = analyse(data, floor, sizes, cfg["canary"])
    within, stricter = conservative(data, judged, cfg["canary"])  # entry 12: described only, no verdict
    target.mkdir(parents=True)
    table = describe(data, table, sizes)
    table.to_csv(target / "models.csv", index=False)
    if extension:
        levels(table).to_csv(target / "levels.csv", index=False)
    pd.DataFrame(rows).assign(analysis=label).to_csv(target / "correlations.csv", index=False)
    if judged:
        pd.DataFrame(judged).assign(analysis=label).to_csv(target / "verdict.csv", index=False)
    pd.DataFrame(within).assign(analysis=f"{label}; within one damage type, no verdict").to_csv(target / "within_type.csv", index=False)
    if stricter:
        pd.DataFrame(stricter).assign(analysis=f"{label}; conservative sensitivity versions, no verdict").to_csv(target / "conservative.csv", index=False)
    first = folder / model_name("none", 0, 0, cfg["seeds"]["inference"][0])
    used = [folder / "endpoint_floor.csv", first / "lesions.csv", first / "slices.csv"] + [folder / n / f for n in names if n not in failed for f in FILES]
    (target / "summary.json").write_text(json.dumps({
        "analysis": label, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "config_sha256": fingerprint(cfg), "canary_settings": cfg["canary"], "noise_floor_loss": floor, "models": data.models, "levels": list(dict.fromkeys(data.level)),
        "failed_models": failed,
        "collapsed": [n for n, s in zip(data.models, data.status) if s == "collapsed"],
        "not_above_chance": [n for n, s in zip(data.models, data.above_chance) if not s], "conclusion": conclusion,
        "inputs": {p.relative_to(folder).as_posix(): sha256(p) for p in used},
        "outputs": {p.name: sha256(p) for p in sorted(target.glob("*.csv"))}}, indent=2))
    return conclusion


def main():
    global STAGE2, OUT
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    for name in ("check", "primary", "extension"):
        what.add_argument(f"--{name}", action="store_true")
    add_results_option(parser)
    args, cfg = parser.parse_args(), load_config()
    STAGE2, OUT = args.results / "stage2", args.results / "stage3"
    names = planned(cfg)
    if args.check:
        missing = missing_files(names, cfg, STAGE2)
        if missing:
            raise SystemExit(f"{len(missing)} input files are missing in {STAGE2}, e.g. {missing[:3]}")
        data, table, failed = load(names, cfg, STAGE2)
        print(f"{len(data.models)} planned models, {len(data.change)} healthy scans, {len(data.lesions['all'])} patients, "
              f"{int(data.lesions['all'].sum())} lesions, failed: {failed}")
        print(table[["model", "status", "above_chance"]].to_string(index=False))
        return
    if args.extension:
        names += [model_name(*r) for r in extension_runs(load_config(REPO_ROOT / "configs" / "block4.yaml"), cfg)]
    target = OUT / ("canary_extension" if args.extension else "canary_primary")
    conclusion = run(names, cfg, STAGE2, target, args.extension)
    print(EXTENDED if args.extension else PRIMARY)
    for version, text in conclusion.items():
        print(f"{version}: {text}")
    for name in ("models", "levels", "correlations", "verdict", "within_type", "conservative"):
        if (target / f"{name}.csv").exists():
            print(f"\n{name}\n" + pd.read_csv(target / f"{name}.csv").drop(columns="analysis", errors="ignore").round(4).to_string(index=False))


if __name__ == "__main__":
    main()
