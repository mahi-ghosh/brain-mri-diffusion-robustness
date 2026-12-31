"""The zip backup, on a tiny throwaway folder."""
import sys
import zipfile

import pytest

from bmdr.config import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import zip_results as zr  # noqa: E402


@pytest.fixture
def results(tmp_path):
    files = {"original/stage1/a.csv": b"1,2\n" * 1000, "original/stage2/m/batches/b.npz": bytes(range(256)), "rerun/stage3/figures/f.png": b"picture", "log.txt": b""}
    for name, data in files.items():
        (tmp_path / "results" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "results" / name).write_bytes(data)
    return tmp_path / "results", tmp_path / "backup", files


def test_everything_is_in_the_zip_and_earlier_backups_stay(results, monkeypatch):
    source, folder, files = results
    times = iter(["2026-12-30_143015", "2026-12-30_143016", "2026-12-30_143016"])
    monkeypatch.setattr(zr.time, "strftime", lambda _: next(times))
    first, count = zr.zip_results(source, folder)
    assert first.name == "results_2026-12-30_143015.zip" and count == 4
    with zipfile.ZipFile(first) as z:
        assert {n: z.read(n) for n in z.namelist()} == {f"results/{n}": d for n, d in files.items()}
    before = first.read_bytes()
    second, _ = zr.zip_results(source, folder)
    with pytest.raises(SystemExit, match="already exists"):                        # the same second: not replaced
        zr.zip_results(source, folder)
    assert sorted(folder.iterdir()) == [first, second] and first.read_bytes() == before
    assert {p.relative_to(source).as_posix(): p.read_bytes() for p in source.rglob("*") if p.is_file()} == files


def test_a_failure_leaves_no_zip(results, monkeypatch):
    source, folder, _ = results
    real = zr.copy_and_hash

    def stopped(f, target=None):
        raise KeyboardInterrupt

    def damaged(f, target=None):
        return real(f, target) + ("" if target else "x")                           # reading the zip back gives something else

    def changed(f, target=None):
        (source / "new.csv").write_text("a run is still writing")
        return real(f, target)

    for replacement, error, words in ((stopped, KeyboardInterrupt, None), (damaged, SystemExit, "does not match"), (changed, SystemExit, "changed while")):
        monkeypatch.setattr(zr, "copy_and_hash", replacement)
        with pytest.raises(error, match=words):
            zr.zip_results(source, folder)
        assert list(folder.iterdir()) == []


def test_no_space_or_no_results_stops_before_starting(results, tmp_path):
    source, folder, _ = results
    with pytest.raises(SystemExit, match="must stay free"):
        zr.zip_results(source, folder, free=lambda _: 1e9)
    with pytest.raises(SystemExit, match="no files"):
        zr.zip_results(tmp_path / "missing", folder)
    assert list(folder.iterdir()) == []
