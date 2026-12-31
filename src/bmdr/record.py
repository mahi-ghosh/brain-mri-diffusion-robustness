"""A small record beside each finished result: what it was made from, and a checksum of every file.

It protects against losing or mixing results without git: finished Stage 1 and 2 results are not run again until someone
removes them, and Stage 2 warns if Stage 1 or its own finished models were made from something else. Only missing files are
noticed, not edited ones; the checksums are kept for comparing by hand.
"""
import hashlib
import json
import math
import os
import platform
from importlib.metadata import PackageNotFoundError, version

import numpy as np

MANIFEST = "manifest.json"
NOT_LISTED = {MANIFEST, "status.json", "internal_thresholds.json", "provenance.jsonl"}  # finish markers, and a log of starts
SAFETY = {"min_free_gb", "hot_c", "hot_minutes", "cool_c", "dry_run_scans"}  # these never change a result


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while part := f.read(1 << 20):
            h.update(part)
    return h.hexdigest()


def settings_code(cfg):
    """A short code for the settings that can change a Stage 1 or 2 result."""
    kept = {k: v for k, v in cfg.items() if k not in ("backup", "synthetic", "canary")}
    kept["stage2"] = {k: v for k, v in cfg["stage2"].items() if k not in SAFETY}
    kept["align"] = {k: v for k, v in cfg["align"].items() if k != "workers"}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()[:16]


def scans_code(cohorts):
    """A short code for the exact scans, their order and their masks. Works on the values, so remaking a file does not matter."""
    h = hashlib.sha256()
    for c in cohorts:
        h.update("|".join(map(str, c.ids)).encode() + np.ascontiguousarray(c.images).tobytes())
        if c.masks is not None:
            h.update(np.ascontiguousarray(c.masks).tobytes())
    return h.hexdigest()[:16]


def environment():
    """For information only."""
    import torch

    def look(name):
        try:
            return version(name)
        except PackageNotFoundError:
            return None
    return {"python": platform.python_version(), **{n: look(n) for n in ("torch", "torchvision", "numpy", "scipy", "pandas")},
            "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}


def write_manifest(folder, made_from, skip=("batches", "cache")):
    """List every result file in the folder. Saved batches are left out: they have their own check when they are reused."""
    files = [p for p in sorted(folder.rglob("*")) if p.is_file() and p.name not in NOT_LISTED and p.suffix in (".csv", ".json", ".npz", ".yaml")
             and not set(p.relative_to(folder).parts[:-1]) & set(skip)]
    (folder / MANIFEST).write_text(json.dumps({
        "made_from": made_from, "environment": environment(), "files": {p.relative_to(folder).as_posix(): sha256(p) for p in files}}, indent=2))


def read_manifest(folder):
    """The record, or None for results made before records existed."""
    record = read_json(folder / MANIFEST) if (folder / MANIFEST).exists() else None
    if record is not None and not isinstance(record.get("files"), dict):
        raise SystemExit(f"{folder / MANIFEST} is damaged: it lists no files. Nothing was run.\nRemove or rename {folder} to make that result again.")
    return record


def read_json(path):
    """Stops with a clear message if the file is empty, cut off or not a record."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        content = None
    if not isinstance(content, dict):
        raise SystemExit(f"{path} is damaged and cannot be read. Nothing was run.\nRemove or rename {path.parent} to make that result again.")
    return content


def is_finished(folder, marker):
    """The marker is written last. With a record, every listed file must also still be there."""
    if not (folder / marker).exists():
        return False
    record = read_manifest(folder)
    return record is None or all((folder / n).exists() for n in record["files"])


def remove_marker(folder, marker):
    """Before a result is made again: without this, a crash halfway would leave the old marker beside half-written files."""
    (folder / marker).unlink(missing_ok=True)


def write_marker(folder, marker, content):
    """Written last. It appears whole or not at all."""
    partial = folder / (marker + ".tmp")
    with open(partial, "w", encoding="utf-8") as f:
        f.write(json.dumps(content, indent=2))
        f.flush()
        os.fsync(f.fileno())
    os.replace(partial, folder / marker)


def stage1_finished(results):
    return is_finished(results / "stage1", "internal_thresholds.json")


def model_finished(stage2, name):
    return is_finished(stage2 / name, "status.json")


# ---- do Stage 1 and Stage 2 belong together? ----------------------------------------------------------------------------------

FACTS = {"settings": "settings", "weights": "model weights", "scans": "scans", "internal_threshold": "internal threshold"}


def internal_threshold(results, scaling):
    """The number Stage 1 saved in its finish marker. Stops if it is not there or not a usable number."""
    path = results / "stage1" / "internal_thresholds.json"
    entry = read_json(path).get(scaling)
    value = entry.get("threshold") if isinstance(entry, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SystemExit(f"{path} has no usable internal threshold for '{scaling}' (found {value}). Nothing was run.\nRemove or rename {path.parent}, then run Stage 1 again.")
    return value


def compare(made_from, now):
    """(what differs, what was never recorded), in words. Exact: saving does not change a number, and saved batches need an exact match too."""
    differs, missing = [], []
    for fact, name in FACTS.items():
        old = made_from.get(fact)
        if old is None:
            missing.append(name)
        elif old != now[fact]:
            number = fact == "internal_threshold" and isinstance(old, (int, float))
            differs.append(f"{name} (recorded {old!r}, now {now[fact]!r}" + (f", difference {abs(old - now[fact]):.3g})" if number else ")"))
    return differs, missing


def mismatches(results, names, scaling, now):
    """Warnings, as lines of text: Stage 1 and the finished Stage 2 models that were made from something else, or that have no record. Empty if all is well."""
    lines, record = [], read_manifest(results / "stage1")
    if record is None:
        lines.append("Stage 1 was NOT CHECKED: it has no record of what it was made from")
    else:
        made = dict(record.get("made_from") or {})
        made["scans"], made["internal_threshold"] = ((made.get(k) or {}).get(scaling) for k in ("scans", "internal_thresholds"))
        differs, missing = compare(made, now)
        lines += [f"Stage 1 does not match: {x}" for x in differs]
        if missing:
            lines.append(f"Stage 1 was only partly checked: its record does not give the {', '.join(missing)}")
    same = {}  # {text: models}, so that many models with one problem take one line
    for name in names:
        if not model_finished(results / "stage2", name):
            continue
        read_json(results / "stage2" / name / "status.json")  # a damaged marker is better found now than hours into the block
        record = read_manifest(results / "stage2" / name)
        if record is None:
            same.setdefault("NOT CHECKED, with no record of what they were made from", []).append(name)
            continue
        differs, missing = compare(record.get("made_from") or {}, now)
        for x in differs:
            same.setdefault(f"made with other {x}", []).append(name)
        if missing:
            same.setdefault(f"only partly checked, with no record of the {', '.join(missing)}", []).append(name)
    return lines + [f"Finished Stage 2 models {text}: {', '.join(who)}" for text, who in same.items()]
