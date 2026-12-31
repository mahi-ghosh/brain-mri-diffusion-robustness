"""The backup script, on a tiny throwaway folder without git."""
import sys

import numpy as np
import pytest

from bmdr.config import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))
from backup_results import FIGURE_FILES, FIGURE_FOLDERS, backup, files_to_copy, sha256  # noqa: E402


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    for name, text in {"docs/DECISIONS.md": "plan", "src/a.py": "x = 1", "results/stage2/m/lesions.csv": "1,2",
                       "results/stage1/old.csv": "3", "results/stage3/canary/c.csv": "4", "results/rerun/stage1/new.csv": "5", "results/original/stage2/m/lesions.csv": "6", "results/original/stage3/figures/figure_7_weight_change_by_layer.png": "drawn", "src/__pycache__/a.pyc": "x", "results/other/x.csv": "no", "data/raw.nii.gz": "scan", "data/private_face_visible/f.png": "face",
                       ".gitignore": "/data/\n/results/\n"}.items():
        (r / name).parent.mkdir(parents=True, exist_ok=True)
        (r / name).write_text(text)
    return r


def test_backup_copies_only_what_is_allowed_and_never_overwrites(repo, tmp_path):
    first, count, _ = backup(repo, tmp_path / "b", "block1", 0)
    got = {p.relative_to(first).as_posix() for p in first.rglob("*") if p.is_file()}
    assert got == {"docs/DECISIONS.md", "src/a.py", "results/stage2/m/lesions.csv", "results/stage1/old.csv", "results/stage3/canary/c.csv", "results/rerun/stage1/new.csv", "results/original/stage2/m/lesions.csv", "results/original/stage3/figures/figure_7_weight_change_by_layer.png",
                   ".gitignore", "SHA256SUMS.txt"}
    lines = (first / "SHA256SUMS.txt").read_text().splitlines()
    assert len(lines) == count == 9 and all(sha256(first / x.split("  ")[1]) == x.split("  ")[0] for x in lines)
    (repo / "results/stage2/m/lesions.csv").write_text("changed")
    second, *_ = backup(repo, tmp_path / "b", "block2", 0)
    assert second != first and (first / "results/stage2/m/lesions.csv").read_text() == "1,2"


def test_backup_stops_when_space_is_low_or_a_scan_slips_in(repo, tmp_path):
    with pytest.raises(RuntimeError, match="PAUSED"):
        backup(repo, tmp_path / "b", "block1", 20, free=lambda _: 19e9)
    assert not list((tmp_path / "b").iterdir())
    (repo / "results/stage2/scan.nii.gz").write_text("scan")
    with pytest.raises(ValueError, match="refusing"):
        files_to_copy(repo)


def test_scan_pixels_are_left_out_and_the_rest_is_unchanged(repo, tmp_path):
    batch = repo / "results/stage1/cache/00000_a.npz"
    batch.parent.mkdir(parents=True)
    arrays = {k: np.random.default_rng(i).random((2, 4, 4), dtype=np.float32) for i, k in enumerate(("map", "mask", "stitch", "x_rec"))}
    np.savez_compressed(batch, **arrays)
    original = sha256(batch)
    done, _, trimmed = backup(repo, tmp_path / "b", "block1", 0)
    copy = np.load(done / "results/stage1/cache/00000_a.npz")
    assert set(copy.files) == {"map", "mask"} and all(np.array_equal(copy[k], arrays[k]) for k in copy.files)
    assert trimmed == 1 and "00000_a.npz" in (done / "SCAN_PIXELS_LEFT_OUT.txt").read_text() and sha256(batch) == original


def test_pictures_in_the_results_are_refused(repo):
    (repo / "results/stage1/side_view.png").write_text("picture")
    with pytest.raises(ValueError, match="refusing"):
        files_to_copy(repo)


def test_every_known_figure_file_is_copied_from_the_approved_folders(repo):
    for folder in FIGURE_FOLDERS:
        for name in FIGURE_FILES:
            (repo / "results" / folder).mkdir(parents=True, exist_ok=True)
            (repo / "results" / folder / name).write_text("drawn")
    names = files_to_copy(repo)
    assert FIGURE_FOLDERS == ("original/stage3/figures", "rerun/stage3/figures", "stage3/figures") and len(FIGURE_FILES) == 32
    assert all(f"results/{folder}/{name}" in names for folder in FIGURE_FOLDERS for name in FIGURE_FILES)


@pytest.mark.parametrize("path", [
    "original/stage3/figures/side_view.png",                               # an unknown name in the approved folder
    "original/stage3/figures/figure_16_new.csv",                           # also when its type is allowed elsewhere
    "original/stage3/figures/figure_7_weight_change_by_layer.svg",
    "original/stage3/figures/more/figure_7_weight_change_by_layer.png",    # a folder inside it
    "original/stage3/figure_7_weight_change_by_layer.png",                 # a known name anywhere else
    "original/stage3/canary_primary/overview.html",
    "original/stage2/figures/figure_7_weight_change_by_layer.png",
    "rerun/stage1/figures/figure_7_weight_change_by_layer.csv"])
def test_other_figure_files_and_places_are_refused(repo, path):
    (repo / "results" / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / "results" / path).write_text("x")
    with pytest.raises(ValueError, match="refusing"):
        files_to_copy(repo)
