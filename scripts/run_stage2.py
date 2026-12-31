"""Stage 2: run ONE block. Follows docs/DECISIONS.md, entry 4.

    python scripts/run_stage2.py --block 1       2a, automatic noise-floor check, then 2b
    python scripts/run_stage2.py --block 2       2c
    python scripts/run_stage2.py --block 3       2d
    python scripts/run_stage2.py --block 4       extension: the extra models in configs/block4.yaml (entries 7 and 8)
    python scripts/run_stage2.py --dry-run       2 otherwise unused healthy scans, every model; time, size and status only

Can be stopped and started again: finished models are kept, and a half-finished one continues from its saved batches.
Finished models are not made again: remove their folders first. Needs Stage 1 in the same results folder.
A block asks before it starts if Stage 1 or finished models were made with other settings, weights, scans or another internal threshold.
Writes to stage2/ in the results folder (default results/rerun/, ignored by git), one folder per model.
"""
import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.atlas import load_prepared, model_brain_oval
from bmdr.config import REPO_ROOT, RESULTS, add_results_option, load_config
from bmdr.damage import apply_damage, damage_check, relative_change
from bmdr.experiment import Cohort
from bmdr.metrics import score_slice
from bmdr.model import anomaly_maps, load_model
from bmdr.record import internal_threshold, mismatches, model_finished, remove_marker, scans_code, settings_code, sha256, stage1_finished, write_manifest, write_marker
from bmdr.splits import check_not_trained_on, split_healthy
from bmdr.stage2 import (Guard, extension_runs, gpu_temperature, healthy_signals, identical_runs, model_name, noise_floor, output_status,
                         paired_difference, score_lesion_maps, substages, summarise_lesions)
from bmdr.thresholds import calibrate, counted_pixels
from run_stage1 import load_cohorts

STAGE1, OUT = RESULTS / "stage1", RESULTS / "stage2"
MAIN = ("brain_oval", "voxel_fpr")
BLOCKS = {"1": ["2a", "2b"], "2": ["2c"], "3": ["2d"], "4": ["extension"]}
EXTENSION = REPO_ROOT / "configs" / "block4.yaml"


def make_log(path):
    path.parent.mkdir(parents=True, exist_ok=True)

    def log(text):
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}"
        print(line, flush=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return log


def check_damage(original, damaged, cfg, folder, log):
    """Measure the damage before the model runs, save it per tensor, and log one line."""
    t = pd.DataFrame(damage_check(original, damaged, cfg["damage"]["min_ndim"]))
    t.to_csv(folder / "damage_check.csv", index=False)
    everything = sum(w.numel() for w in damaged.values())
    total = {"relative_change": relative_change(original, damaged, cfg["damage"]["min_ndim"]), "weights_targeted": int(t["weights"].sum()), "weights_in_unet": everything,
             "zero_share_of_targeted": t["zero_after"].sum() / t["weights"].sum(),
             "zero_share_before": t["zero_before"].sum() / t["weights"].sum(),
             "change_over_std_median": t["change_over_std"].median(), "change_over_std_min": t["change_over_std"].min(),
             "change_over_std_max": t["change_over_std"].max(), "most_values_in_a_channel": int(t["most_values_in_a_channel"].max())}
    (folder / "damage_check.json").write_text(json.dumps(total, indent=2, default=float))
    log("  damage check: " + ", ".join(f"{k} {v:.6g}" for k, v in total.items()))


def provenance(run, cfg):
    """Where an output came from. These become columns in every table and a text entry in every array file."""
    kind, level, damage_seed, seed = run
    return {"model": model_name(*run), "damage": kind, "level": level, "damage_seed": damage_seed, "sampling_seed": seed,
            "config_sha256": hashlib.sha256(yaml.safe_dump(cfg, sort_keys=False).encode()).hexdigest()[:16]}


def stamp(folder, origin):
    """Add the provenance columns to every table in the folder."""
    for path in folder.glob("*.csv"):
        t = pd.read_csv(path)
        t.drop(columns=[c for c in origin if c in t]).assign(**origin).to_csv(path, index=False)


def save_arrays(path, maps, ids, thresholds, details=None):
    """Full maps, plus each threshold's yes/no flags packed 8 to a byte (undo with np.unpackbits)."""
    flags = {"flags__" + "__".join(k): np.packbits(maps > t, axis=-1) for k, t in thresholds.items()}
    np.savez_compressed(path, maps=maps, ids=np.array(ids), **flags, **(details or {}))


def run_model(run, cfg, model, original, cohorts, oval, log, guard, inputs=None):
    """Damage, check, run, score and save one model. Returns its status."""
    kind, level, damage_seed, seed = run
    name, start = model_name(*run), time.perf_counter()
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    remove_marker(folder, "status.json")
    log(f"{name}: start")
    origin = provenance(run, cfg)
    with open(folder / "provenance.jsonl", "a", encoding="utf-8") as f:  # one line per start, so restarts are visible
        f.write(json.dumps({"started": time.strftime("%Y-%m-%d %H:%M:%S"), **origin, "config": cfg}) + "\n")
    damaged = apply_damage(original, kind, level, damage_seed, cfg["damage"]["min_ndim"])
    check_damage(original, damaged, cfg, folder, log)
    model.unet.load_state_dict(damaged, strict=True)
    reference = name == model_name("none", 0, 0, cfg["seeds"]["inference"][0])
    cache = STAGE1 / "cache" / cfg["atlas"]["main_scaling"] if reference else folder / "batches"  # seed 0 was run in Stage 1

    out = {n: anomaly_maps(model, c.images, seed, cfg["model"]["batch_size"], True, cache, guard) for n, c in cohorts.items()}
    status = {n: output_status(*out[n], c.images, oval, cfg["stage2"]["collapse_correlation"]) for n, c in cohorts.items()}
    # Failed: a non-number anywhere. Collapsed: judged on the 100 reserved healthy scans only, the same way for every model.
    worst = "failed" if any(s[0] == "failed" for s in status.values()) else status["healthy_test"][0]
    record = {**origin, "status": worst, "maps_from": "Stage 1 batches" if reference else "this run",
              "input_rebuild_correlation": {n: s[1] for n, s in status.items()}}
    if worst != "ok":
        log(f"  WARNING: {name} {worst}: {status}")
    if worst != "failed":
        images = cohorts["calibration"].images
        own = calibrate(out["calibration"][0], images, cfg)  # healthy scans only
        if reference:
            (OUT / "undamaged_thresholds.json").write_text(json.dumps({"|".join(k): v for k, v in own.items()}, indent=2))
        kept = {tuple(k.split("|")): v for k, v in json.loads((OUT / "undamaged_thresholds.json").read_text()).items()}
        thresholds = {(p, *k): v for p, group in (("a_keep", kept), ("b_recalibrated", own)) for k, v in group.items()}
        first = model_name("none", 0, 0, cfg["seeds"]["inference"][0])
        pd.DataFrame([(*k, v, len(images), first if k[0] == "a_keep" else name) for k, v in thresholds.items()],
                     columns=["policy", "counting", "rule", "threshold", "healthy_scans_used", "set_on_model"]).to_csv(
            folder / "thresholds.csv", index=False)
        if min(own.values()) <= 0:
            log("  WARNING: a threshold is 0, so every pixel the model repainted counts as flagged")

        maps, details = out["healthy_test"]
        healthy = cohorts["healthy_test"]
        signals = healthy_signals(maps, details, healthy.images, healthy.ids, oval, kept[MAIN])
        signals.to_csv(folder / "healthy_signals.csv", index=False)
        paired_difference(signals, pd.read_csv(OUT / model_name("none", 0, 0, cfg["seeds"]["inference"][0]) / "healthy_signals.csv")
                          ).to_csv(folder / "healthy_signals_minus_undamaged.csv", index=False)

        save_arrays(folder / "healthy_test.npz", maps, healthy.ids, thresholds,
                    {**{k: details[k] for k in ("x_rec_orig", "mask")}, "provenance": json.dumps(origin)})
        save_arrays(folder / "lesion.npz", out["lesion"][0], cohorts["lesion"].ids, thresholds,
                    {"mask": out["lesion"][1]["mask"], "provenance": json.dumps(origin)})

        score(folder, out, cohorts, thresholds, cfg)
    stamp(folder, origin)
    record["seconds"] = round(time.perf_counter() - start)
    made_from = dict(inputs or {})
    if not reference:  # every damaged model is compared with these files
        first = OUT / model_name("none", 0, 0, cfg["seeds"]["inference"][0])
        made_from["reference"] = {n: sha256(p) for n, p in reference_files(first).items() if p.exists()}
    write_manifest(folder, made_from)
    write_marker(folder, "status.json", record)  # last: it marks the model as finished
    log(f"{name}: {worst}, {record['seconds']} s")
    return worst


def reference_files(first):
    """What every other model takes from the undamaged reference run."""
    return {"undamaged_thresholds.json": first.parent / "undamaged_thresholds.json",
            **{n: first / n for n in ("lesions.csv", "slices.csv", "healthy_signals.csv")}}


def split_key(d):
    key = pd.DataFrame(d.pop("key").tolist(), columns=["policy", "counting", "rule"], index=d.index)
    return pd.concat([key, d], axis=1)


def score(folder, out, cohorts, thresholds, cfg):
    """Lesions (masks used here only), false alarms, and flips against the undamaged seed-0 model."""
    first, keys = OUT / model_name("none", 0, 0, cfg["seeds"]["inference"][0]), ["policy", "counting", "rule"]
    lesion = cohorts["lesion"]
    lesions = split_key(score_lesion_maps(out["lesion"][0], lesion.masks, lesion.ids, thresholds, cfg))
    lesions.insert(4, "site", lesions["case"].str.extract(r"(r\d+)s", expand=False))
    lesions.to_csv(folder / "lesions.csv", index=False)
    rows = []
    for cohort in ("healthy_test", "lesion"):
        c = cohorts[cohort]
        counted = counted_pixels(c.images, cfg)
        for key, thr in thresholds.items():
            for i, case in enumerate(c.ids):
                mask = None if c.masks is None else c.masks[i]
                rows.append({"key": key, "cohort": cohort, "case": case, **score_slice(out[cohort][0][i] > thr, counted[key[1]][i], mask)})
    slices = split_key(pd.DataFrame(rows))
    slices.to_csv(folder / "slices.csv", index=False)
    before = pd.read_csv(first / "lesions.csv")
    pd.concat([summarise_lesions(g, before[(before[keys] == list(k)).all(axis=1)], cfg).assign(**dict(zip(keys, k)))
               for k, g in lesions.groupby(keys)]).to_csv(folder / "summary_lesions.csv", index=False)
    slices["flag_before"] = slices.merge(pd.read_csv(first / "slices.csv"), on=[*keys, "cohort", "case"], how="left",
                                         validate="one_to_one")["any_flag_y"].astype(bool).to_numpy()
    slices.groupby([*keys, "cohort"]).apply(lambda g: pd.Series({
        "slices": len(g), "pixels_flagged": g["false_px"].sum() / g["healthy_px"].sum(), "slices_with_any_flag": g["any_flag"].mean(),
        "blobs_per_slice": g["false_blobs"].mean(), "slices_lost_flag": (g["flag_before"] & ~g["any_flag"]).sum(),
        "slices_gained_flag": (~g["flag_before"] & g["any_flag"]).sum()}), include_groups=False).reset_index().to_csv(
        folder / "summary_false_alarms.csv", index=False)


def dry_run(cfg, model, original, oval):
    """Every model on 2 healthy scans the study does not otherwise use. Only time, file size and status are reported."""
    s, folder = cfg["stage1"], OUT.parent / "stage2_dry_run"
    log = make_log(folder / "log.txt")
    images, ids, _ = load_prepared(REPO_ROOT / cfg["dlbs"]["prepared_dir"], False, cfg["atlas"]["main_scaling"])
    ages = pd.read_csv(REPO_ROOT / cfg["dlbs"]["prepared_dir"] / "scans.csv").set_index("scan")["age"]
    sizes = [s["n_reset_internal"], s["n_calibration"], s["n_healthy_test"], cfg["stage2"]["dry_run_scans"]]
    *used, spare = split_healthy([p for p in ids if ages[p] >= cfg["dlbs"]["min_age"]], sizes, s["split_seed"])
    real = load_cohorts(cfg, cfg["atlas"]["main_scaling"])
    if [list(c.ids) for c in real[:3]] != used or set(spare) & set(sum(used, [])):
        raise ValueError("the trial scans overlap the study's scans")
    check_not_trained_on(spare)
    where = {p: i for i, p in enumerate(ids)}
    trial, rows = images[[where[p] for p in spare]], []
    runs = [("none", 0, 0, cfg["seeds"]["inference"][0])] + sum(substages(cfg).values(), [])
    for run in runs:
        name = model_name(*run)
        (folder / name).mkdir(parents=True, exist_ok=True)
        damaged = apply_damage(original, *run[:3], cfg["damage"]["min_ndim"])
        check_damage(original, damaged, cfg, folder / name, log)
        model.unet.load_state_dict(damaged, strict=True)
        start = time.perf_counter()
        maps, details = anomaly_maps(model, trial, run[3], cfg["model"]["batch_size"], True)
        seconds = time.perf_counter() - start
        np.savez_compressed(folder / name / "trial.npz", map=maps, **details)
        rows.append({"model": name, "seconds": seconds, "megabytes": (folder / name / "trial.npz").stat().st_size / 1e6,
                     "status": output_status(maps, details, trial, oval, cfg["stage2"]["collapse_correlation"])[0], "gpu_c": gpu_temperature()})
        log(f"{name}: {rows[-1]}")
    pd.DataFrame(rows).to_csv(folder / "timing.csv", index=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--block", choices=list(BLOCKS))
    what.add_argument("--dry-run", action="store_true")
    add_results_option(parser)
    args, cfg = parser.parse_args(), load_config()
    global STAGE1, OUT
    STAGE1, OUT = args.results / "stage1", args.results / "stage2"
    if not stage1_finished(args.results):
        raise SystemExit(f"Stage 1 is not finished in {STAGE1}. Run scripts/run_stage1.py first.")
    if args.block and not unfinished(args.block, cfg):
        raise SystemExit(f"Stage 2, Block {args.block} results already exist in {OUT}, so nothing was run.\n"
                         "To rerun, remove or rename the folders of its models, then start again.")
    scaling = cfg["atlas"]["main_scaling"]
    internal = internal_threshold(args.results, scaling)  # set in Stage 1; it never changes
    if args.block:  # before the model is loaded and before anything is written
        reset, calibration, healthy_test, lesion = load_cohorts(cfg, scaling)
        inputs = {"settings": settings_code(cfg), "weights": sha256(REPO_ROOT / cfg["model"]["weights"]), "internal_threshold": internal,
                  "scans": scans_code((reset, calibration, healthy_test, lesion))}
        warnings = mismatches(args.results, all_models(cfg), scaling, inputs)
        if warnings:
            ask_to_continue(warnings)
    model = load_model(cfg)
    model.masking_threshold = internal
    original = {k: v.detach().clone() for k, v in model.unet.state_dict().items()}
    oval = model_brain_oval(cfg["atlas"], cfg["model"]["image_size"])
    if args.dry_run:
        return dry_run(cfg, model, original, oval)
    log = make_log(OUT / "log.txt")
    for x in warnings:
        log(f"WARNING: {x}")
    if warnings:
        log("Continuing: the question 'Would you like to continue?' was answered with yes.")
    (OUT / f"config_block{args.block}.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")
    if args.block == "4":
        shutil.copy2(EXTENSION, OUT / "config_block4_runs.yaml")
    cohorts = {"calibration": calibration, "healthy_test": healthy_test, "lesion": lesion}
    run_block(args.block, cfg, model, original, cohorts, oval, log, Guard(cfg, OUT, log), inputs)
    for x in warnings:  # again, so it is not lost above hours of output
        log(f"WARNING, from the start of this block: {x}")


def ask_to_continue(warnings):
    """Show the warnings and ask. Stops on any answer but yes, and if nobody can see or answer the question."""
    text = "\n".join(f"WARNING: {x}" for x in warnings) + "\nThese results may not belong together."
    seen = next((s for s in (sys.stdout, sys.stderr) if s is not None and s.isatty()), None)  # one of them may go to a file
    answer = None
    if seen is not None and sys.stdin is not None and sys.stdin.isatty():
        print(f"{text}\nWould you like to continue? [y/N]: ", end="", file=seen, flush=True)
        try:
            answer = input()
        except EOFError:
            pass
    if answer is None:
        raise SystemExit(f"{text}\nNobody can answer the question whether to continue, so nothing was run. Start this command yourself in a PowerShell window to answer it.")
    if answer.strip().lower() not in ("y", "yes"):
        raise SystemExit("Stopped. Nothing was run and no result was changed.")


def all_models(cfg):
    """Every Stage 2 model by name, whichever block it belongs to, so renamed old copies are not looked at."""
    runs = [("none", 0, 0, cfg["seeds"]["inference"][0]), *sum(substages(cfg).values(), []), *extension_runs(load_config(EXTENSION), cfg)]
    return [model_name(*r) for r in runs]


def block_parts(block, cfg):
    """{part: runs}. The undamaged reference comes first if it is not there yet; it is scored from the saved Stage 1 batches."""
    reference, plan = ("none", 0, 0, cfg["seeds"]["inference"][0]), {**substages(cfg), "extension": extension_runs(load_config(EXTENSION), cfg)}
    parts = {p: plan[p] for p in BLOCKS[block]}
    if not model_finished(OUT, model_name(*reference)):
        first = next(iter(parts))
        parts[first] = [reference, *parts[first]]
    return parts


def unfinished(block, cfg):
    return [n for runs in block_parts(block, cfg).values() for n in (model_name(*r) for r in runs) if not model_finished(OUT, n)]


def run_block(block, cfg, model, original, cohorts, oval, log, guard, inputs=None):
    """Run the block's parts in order, except models that are already finished. Returns {model: status}."""
    result, parts = {}, block_parts(block, cfg)
    for part, runs in parts.items():
        for r in runs:
            name = model_name(*r)
            if model_finished(OUT, name):
                log(f"{name}: already finished, kept")
                result[name] = json.loads((OUT / name / "status.json").read_text())["status"]
            else:
                result[name] = run_model(r, cfg, model, original, cohorts, oval, log, guard, inputs)
        if part == "2a" and not noise_floor_ok(cfg, log):
            log("WARNING: the noise-floor check did not pass (reason above), so read the Stage 2 results with care. Continuing.")
    log(f"BLOCK {block} FINISHED {result}")
    return result


def noise_floor_ok(cfg, log):
    names = [model_name("none", 0, 0, s) for s in (cfg["seeds"]["inference"][0], *cfg["stage2"]["undamaged_extra_seeds"])]
    if any(json.loads((OUT / n / "status.json").read_text())["status"] != "ok" for n in names):
        log("An undamaged run failed or collapsed.")
        return False
    table, too_far = noise_floor({n: pd.read_csv(OUT / n / "lesions.csv") for n in names}, cfg)
    origin = provenance(("none", 0, 0, cfg["seeds"]["inference"][0]), cfg)
    table.assign(config_sha256=origin["config_sha256"]).to_csv(OUT / "noise_floor.csv", index=False)
    same = identical_runs({n: [np.load(OUT / n / f"{c}.npz")["maps"] for c in ("healthy_test", "lesion")] for n in names})
    if same:
        log(f"IDENTICAL undamaged runs {same}: the sampling seed is probably not being applied.")
    worst = table[table["size"] == "all"][["difference", "flips"]].max()
    log(f"NOISE FLOOR: largest difference {worst['difference']:.3f}, largest flip share {worst['flips']:.3f}; disagree substantially: {too_far}")
    return not too_far and not same


if __name__ == "__main__":
    sys.exit(main())
