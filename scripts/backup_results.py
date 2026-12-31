"""Copy Stage 1, 2 and 3 results, code, config and decisions to a new dated folder, and check every copy. Optional.

    python scripts/backup_results.py --label block1 --folder E:/backups      without --folder: backup.folder in configs/default.yaml

Never deletes or overwrites: each backup is a new folder. Stops if the backup drive would drop below the limit.
Raw scans, prepared scans, model weights and the face-visible folder are never copied.
The model's batch files also hold two arrays made mostly of original scan pixels (`stitch` and `x_rec`: only the masked part is repainted).
Those two are left out of the copy; every other array is kept and compared with the original value by value.
"""
import argparse
import shutil
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT, load_config  # noqa: E402
from bmdr.record import sha256  # noqa: E402

FORBIDDEN_FOLDERS = {"data", "weights", "private_face_visible", ".venv"}
FORBIDDEN_TYPES = (".nii", ".nii.gz", ".dcm", ".h5", ".pt", ".pth", ".tar", ".tar.gz", ".zip")
CODE_FOLDERS = ("configs", "docs", "scripts", "src", "tests", "third_party")  # plus the files in the top folder
RESULT_FOLDERS = tuple(f"{place}stage{n}" for place in ("original/", "rerun/", "") for n in (1, 2, 3))  # the last: made with --results results
RESULT_TYPES = {".csv", ".json", ".jsonl", ".yaml", ".txt", ".npz"}  # tables, logs and arrays; no pictures
FIGURE_FOLDERS = tuple(f"{f}/figures" for f in RESULT_FOLDERS if f.endswith("stage3"))  # the only folders that may hold figures
FIGURES = ("figure_1_how_it_works", "figure_2_lesions_found", "figure_3_found_and_false_alarms", "figure_4_weight_change_and_loss", "figure_5_lesion_size", "figure_6_canary_signals",
           "figure_7_weight_change_by_layer", "figure_8_lesions_lost_and_gained", "figure_9_canary_scatter", "figure_10_detection_and_false_alarms", "figure_11_beyond_chance_and_mirror",
           "figure_12_overlap_rule", "figure_13_healthy_signals", "figure_14_noise_floor", "figure_15_false_regions")
FIGURE_FILES = {f"{name}{kind}" for name in FIGURES for kind in (".png", ".csv")} | {"table_all_models.csv", "overview.html"}  # written by make_figures.py
SCAN_ARRAYS = {"stitch", "x_rec"}  # mostly original scan pixels


def files_to_copy(repo):
    """Code, config and docs, plus the Stage 1, 2 and 3 results folders. Of drawn figures, only the files that make_figures.py writes, in stage3/figures/."""
    code = [p for p in repo.iterdir() if p.is_file()] + [p for f in CODE_FOLDERS for p in (repo / f).rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    code = [p.relative_to(repo).as_posix() for p in code]
    results = [p.relative_to(repo).as_posix() for f in RESULT_FOLDERS for p in (repo / "results" / f).rglob("*")
               if p.is_file()]
    names = sorted({*code, *results})
    # The model's own code keeps text lists in third_party/autoDDPM/data, so only the first folder decides for code files.
    bad = [n for n in names if n.split("/")[0] in FORBIDDEN_FOLDERS or "private_face_visible" in n or n.lower().endswith(FORBIDDEN_TYPES)]
    drawn = {f"results/{folder}/{name}" for folder in FIGURE_FOLDERS for name in FIGURE_FILES}
    bad += [n for n in results if n not in drawn and (Path(n).suffix.lower() not in RESULT_TYPES or "figures" in Path(n).parts)]
    if bad:
        raise ValueError(f"refusing to back up: {bad[:3]}")
    return names


def copy_checked(source, target):
    """Copy one file and check it. Returns (checksum of the copy, True if scan pixels were left out)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix == ".npz":
        with zipfile.ZipFile(source) as z:
            has_scan = any(n.removesuffix(".npy") in SCAN_ARRAYS for n in z.namelist())
        if has_scan:
            with np.load(source, allow_pickle=False) as z:
                keep = {k: z[k] for k in z.files if k not in SCAN_ARRAYS}
            np.savez_compressed(target, **keep)
            with np.load(target, allow_pickle=False) as copy:
                same = set(copy.files) == set(keep) and all(
                    copy[k].dtype == v.dtype and copy[k].shape == v.shape and copy[k].tobytes() == v.tobytes() for k, v in keep.items())
            if not same:
                raise RuntimeError(f"the copy of {source} does not match the original")
            return sha256(target), True
    before = sha256(source)
    shutil.copy2(source, target)
    if sha256(target) != before:
        raise RuntimeError(f"the copy of {source} does not match the original")
    return before, False


def backup(repo, folder, label, min_free_gb, free=lambda p: shutil.disk_usage(p).free):
    repo, target = Path(repo), Path(folder) / f"{time.strftime('%Y-%m-%d_%H%M%S')}_{label}"
    names = files_to_copy(repo)
    size = sum((repo / n).stat().st_size for n in names)
    Path(folder).mkdir(parents=True, exist_ok=True)
    left = (free(folder) - size) / 1e9
    if left < min_free_gb:
        raise RuntimeError(f"backup PAUSED: it would leave {left:.1f} GB free, below the {min_free_gb} GB limit")
    target.mkdir()  # an error if it already exists, so nothing is ever overwritten
    with ThreadPoolExecutor(6) as pool:
        copied = list(pool.map(lambda n: copy_checked(repo / n, target / n), names))
    lines = [f"{code}  {n}" for n, (code, _) in zip(names, copied, strict=True)]
    (target / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    trimmed = [n for n, (_, cut) in zip(names, copied, strict=True) if cut]
    if trimmed:
        (target / "SCAN_PIXELS_LEFT_OUT.txt").write_text(
            "In these files the arrays stitch and x_rec were left out, because they hold original scan pixels.\n" + "\n".join(trimmed) + "\n",
            encoding="utf-8", newline="\n")
    return target, len(lines), len(trimmed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--label", required=True, choices=["test", "block1", "block1_with_stage1", "block2", "block3", "block4", "stage3"])
    b = load_config()["backup"]
    parser.add_argument("--folder", default=b["folder"], help="where the dated backup folders go (default: %(default)s)")
    args = parser.parse_args()
    done, count, trimmed = backup(REPO_ROOT, args.folder, args.label, b["min_free_gb"])
    print(f"{count} files, all copies checked, scan pixels left out of {trimmed}: {done}")
