"""Align every DLBS first-visit scan to the ATLAS space and save the slices the study needs.

Does NOT run the model. Each finished scan is saved at once, so the script can be stopped and run again.
Writes to data/processed/dlbs/ (ignored by git): cache/ (one file per scan), images.npz (both brightness scalings)
and scans.csv, plus left_out.csv.

The dataset may change over time. A person whose scan or age is missing, or whose scan cannot be aligned, is left out with a warning.
The original study had 464 people; another number is only reported. The random split into groups then changes too.
"""
import json
import os
import sys
import tarfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.align import align_to_template  # noqa: E402
from bmdr.atlas import SCALINGS, axial_slice, defacing_damage, is_damaged, model_input, save_images  # noqa: E402
from bmdr.config import REPO_ROOT, load_config  # noqa: E402


def get_template(cfg):
    """Copy the MNI template out of the ATLAS archive (one small file)."""
    path = REPO_ROOT / cfg["align"]["template"]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(REPO_ROOT / cfg["atlas"]["archive"], "r|gz") as tar:
            for member in tar:
                if member.name.endswith("/MNI152NLin2009aSym.nii.gz"):
                    path.write_bytes(tar.extractfile(member).read())
                    break
            else:
                raise SystemExit("the MNI template is not in the ATLAS archive")
    return path


def pick_scan(folder, person):
    """One scan per person. If a scan was repeated because the person moved, use the last one."""
    return sorted(folder.glob(f"{person}/ses-wave1/anat/*_T1w.nii.gz"))[-1]


def settings(cfg):
    """Everything that changes a saved slice. A saved file made with other settings is not reused."""
    return json.dumps({"align": {k: v for k, v in cfg["align"].items() if k not in ("workers", "min_score")},
                       "slice": cfg["atlas"]["slice_index"]}, sort_keys=True)


def is_done(path, cfg):
    return path.exists() and str(np.load(path)["settings"]) == settings(cfg)


def prepare_one(person, scan, template, cache, cfg):
    volume, blank, score, params = align_to_template(scan, template, cfg["align"])
    part = axial_slice(volume, cfg["atlas"])
    tmp = cache / f"{person}.tmp.npz"
    np.savez_compressed(tmp, part=part, blank=blank, score=score, params=params, scan=scan.name,
                        settings=settings(cfg))
    os.replace(tmp, cache / f"{person}.npz")


def main():
    cfg = load_config()
    a, d = cfg["atlas"], cfg["dlbs"]
    out = REPO_ROOT / d["prepared_dir"]
    cache = out / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    template, source, start = get_template(cfg), REPO_ROOT / d["folder"], time.time()
    people = pd.read_csv(source / "participants.tsv", sep="\t").set_index("participant_id")["AgeMRI_W1"]
    left_out = {p: "no age" for p in people.index[pd.to_numeric(people, errors="coerce").isna()]}
    todo = [p for p in people.index if p not in left_out and not is_done(cache / f"{p}.npz", cfg)]
    left_out |= {p: "no scan" for p in todo if not list(source.glob(f"{p}/ses-wave1/anat/*_T1w.nii.gz"))}
    todo = [p for p in todo if p not in left_out]
    print(f"{len(people)} people, {len(todo)} still to align", flush=True)
    with ProcessPoolExecutor(cfg["align"]["workers"]) as pool:
        jobs = {pool.submit(prepare_one, p, pick_scan(source, p), template, cache, cfg): p for p in todo}
        for n, job in enumerate(as_completed(jobs), 1):
            error = job.exception()
            if isinstance(error, BrokenProcessPool):  # the computer's problem, for example too little memory, not the scan's
                raise error
            if error:  # one bad scan must not stop the rest
                left_out[jobs[job]] = f"{type(error).__name__}: {error}"
            if n % 25 == 0:
                print(f"{n}/{len(jobs)} after {time.time() - start:.0f} s", flush=True)

    for person, why in sorted(left_out.items()):
        print(f"WARNING: {person} left out: {why}")
    people = people.drop(list(left_out))
    if people.empty:
        raise SystemExit("no usable healthy scan was found")
    if len(people) != d["expected_people"]:
        print(f"WARNING: {len(people)} usable people; the original study had {d['expected_people']}. The groups and results will differ from the original ones.")
    images, rows = {s: [] for s in SCALINGS}, []
    for person, age in people.items():
        r = np.load(cache / f"{person}.npz")
        area = defacing_damage(r["part"], float(r["blank"]), a)
        poor = float(r["score"]) < cfg["align"]["min_score"]
        reason = "defacing cut into the brain" if is_damaged(area, a) else "poor alignment" if poor else ""
        for s in SCALINGS:
            images[s].append(model_input(r["part"], a, s, cfg["model"]["image_size"]))
        rows.append({"scan": person, "age": int(age), "file": str(r["scan"]), "alignment_score": round(float(r["score"]), 4),
                     "blank_in_brain_mm2": area, "excluded": bool(reason), "reason": reason})
    table = pd.DataFrame(rows)
    save_images(out / "images.npz", list(people.index), images)
    table.to_csv(out / "scans.csv", index=False)
    pd.DataFrame(sorted(left_out.items()), columns=["scan", "reason"]).to_csv(out / "left_out.csv", index=False)
    older = table[table.age >= d["min_age"]]
    print(f"{len(table)} people ({int(table.excluded.sum())} excluded); aged {d['min_age']}+: {len(older)} "
          f"({int(older.excluded.sum())} excluded). {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
