"""Zip the whole results folder into backup/, with the date and time in the name, and check every file in the zip. CPU only.

    python scripts/zip_results.py

Writes backup/results_<date>_<time>.zip. Only reads results/, and never replaces or deletes an earlier backup.
The zip holds everything in results/, also original scan pixels (in the saved batches): never share it.
backup/ is on the same drive as the results, so copy important zips to another drive.
"""
import hashlib
import shutil
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT  # noqa: E402

PACKED = {".npz", ".png", ".zip"}  # already compressed, so they are stored as they are
SPARE_GB = 5  # free space that must be left on the drive


def contents(results):
    """{file: (size, time of last change)}, to notice if a run is writing to the folder."""
    return {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(results.rglob("*")) if p.is_file()}


def copy_and_hash(source, target=None):
    h = hashlib.sha256()
    while part := source.read(1 << 20):
        h.update(part)
        if target:
            target.write(part)
    return h.hexdigest()


def zip_results(results, folder, free=lambda p: shutil.disk_usage(p).free):
    """Returns (zip file, number of files). The zip gets its final name only after every file in it has been checked."""
    files = contents(results) if results.is_dir() else {}
    if not files:
        raise SystemExit(f"There are no files in {results}, so no backup was made.")
    folder.mkdir(parents=True, exist_ok=True)
    left = (free(folder) - sum(size for size, _ in files.values())) / 1e9
    if left < SPARE_GB:
        raise SystemExit(f"No backup was made: it could leave only {left:.1f} GB free, and {SPARE_GB} GB must stay free.")
    done = folder / f"results_{time.strftime('%Y-%m-%d_%H%M%S')}.zip"
    partial = done.with_name(done.name + ".partial")
    if done.exists() or partial.exists():
        raise SystemExit(f"{done} already exists. Wait a second and try again.")
    try:
        codes = {}
        with zipfile.ZipFile(partial, "x") as z:
            for p in files:
                info = zipfile.ZipInfo.from_file(p, f"results/{p.relative_to(results).as_posix()}")
                info.compress_type = zipfile.ZIP_STORED if p.suffix.lower() in PACKED else zipfile.ZIP_DEFLATED
                with open(p, "rb") as source, z.open(info, "w") as target:
                    codes[info.filename] = copy_and_hash(source, target)
        with zipfile.ZipFile(partial) as z:
            if sorted(z.namelist()) != sorted(codes):
                raise SystemExit("No backup was made: the zip does not hold the same files as the results folder.")
            for name, code in codes.items():
                with z.open(name) as f:
                    if copy_and_hash(f) != code:
                        raise SystemExit(f"No backup was made: {name} in the zip does not match the original.")
        if contents(results) != files:
            raise SystemExit("No backup was made: the results changed while they were being zipped. Wait until the run is finished, then try again.")
        partial.rename(done)
    finally:
        partial.unlink(missing_ok=True)  # after a failure or Ctrl+C; a finished zip has its final name already
    return done, len(files)


if __name__ == "__main__":
    print("Zipping and checking the results folder. This can take a minute.", flush=True)
    made, count = zip_results(REPO_ROOT / "results", REPO_ROOT / "backup")
    print(f"{count} files, every one checked, {made.stat().st_size / 1e9:.2f} GB: {made}")
