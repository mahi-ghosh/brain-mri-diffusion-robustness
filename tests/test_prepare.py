"""The prepare scripts carry on when a dataset has changed: bad or missing scans are left out and listed. Made-up scans only."""
import copy
import gzip
import io
import sys
import tarfile

import nibabel as nib
import numpy as np
import pandas as pd
import pytest

from bmdr.atlas import load_prepared
from bmdr.config import REPO_ROOT, load_config

sys.path.insert(0, str(REPO_ROOT / "scripts"))
import prepare_atlas  # noqa: E402
import prepare_dlbs  # noqa: E402

cfg = load_config()


def scan(shape, value=100):
    affine = np.eye(4)
    affine[:3, 3] = cfg["atlas"]["expected_origin"]
    volume = np.zeros(shape, np.uint8)
    volume[20:180, 20:215] = value  # covers the whole brain oval, so nothing looks like defacing
    return gzip.compress(nib.Nifti1Image(volume, affine).to_bytes(), 1)


@pytest.fixture
def small(tmp_path):
    c = copy.deepcopy(cfg)
    c["atlas"].update(archive=str(tmp_path / "atlas.tar.gz"), prepared_dir=str(tmp_path / "atlas"))
    c["dlbs"].update(folder=str(tmp_path / "raw"), prepared_dir=str(tmp_path / "dlbs"))
    c["align"].update(template=str(tmp_path / "template.nii.gz"), workers=1)
    return c


def write_archive(path, files):
    with tarfile.open(path, "w:gz", compresslevel=1) as tar:
        for (name, kind), data in files.items():
            info = tarfile.TarInfo(f"ATLAS_2/Training/R001/{name}/ses-1/anat/{name}_ses-1_space-MNI152NLin2009aSym_{kind}.nii.gz")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_atlas_leaves_out_what_it_cannot_use(small, monkeypatch, capsys):
    good, image, mask = scan(cfg["atlas"]["expected_shape"]), "T1w", "label-L_desc-T1lesion_mask"
    write_archive(small["atlas"]["archive"], {
        ("sub-r001s001", image): good, ("sub-r001s001", mask): good,
        ("sub-r001s002", image): good,                                                  # the mask was removed
        ("sub-r001s003", image): scan([50, 210, 100]), ("sub-r001s003", mask): good,    # another space
        ("sub-r001s004", image): good, ("sub-r001s004", mask): b"",                     # an empty file
        ("sub-r001s005", mask): good})                                                  # the image was removed
    monkeypatch.setattr(prepare_atlas, "load_config", lambda: small)
    prepare_atlas.main()
    images, ids, masks = load_prepared(small["atlas"]["prepared_dir"], True, "brain")
    assert ids == ["sub-r001s001"] and images.shape == (1, 128, 128) and masks.any()
    left = pd.read_csv(f"{small['atlas']['prepared_dir']}/left_out.csv").set_index("scan")["reason"]
    assert list(left.index) == [f"sub-r001s00{i}" for i in (2, 3, 4, 5)]
    assert "no lesion mask" in left["sub-r001s002"] and "space" in left["sub-r001s003"] and "no image" in left["sub-r001s005"]
    assert "original study had 655" in capsys.readouterr().out


def test_an_archive_without_usable_scans_still_stops(small, monkeypatch):
    write_archive(small["atlas"]["archive"], {("sub-r001s001", "T1w"): b"broken"})
    monkeypatch.setattr(prepare_atlas, "load_config", lambda: small)
    with pytest.raises(SystemExit, match="no usable scan"):
        prepare_atlas.main()


def test_dlbs_leaves_out_people_without_a_usable_scan(small, tmp_path, monkeypatch, capsys):
    (tmp_path / "raw").mkdir()
    (tmp_path / "template.nii.gz").write_bytes(b"not read, because nothing can be aligned")
    pd.DataFrame({"participant_id": ["sub-1", "sub-2", "sub-3", "sub-4"], "AgeMRI_W1": [60, 61, None, 62]}).to_csv(tmp_path / "raw/participants.tsv", sep="\t", index=False)
    broken = tmp_path / "raw/sub-4/ses-wave1/anat/sub-4_T1w.nii.gz"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(b"broken")
    cache = tmp_path / "dlbs/cache"
    cache.mkdir(parents=True)
    part = np.zeros((197, 233), np.float32)
    part[20:180, 20:215] = 1
    np.savez_compressed(cache / "sub-1.npz", part=part, blank=0.0, score=0.9, params=[0], scan="a", settings=prepare_dlbs.settings(small))  # aligned earlier
    monkeypatch.setattr(prepare_dlbs, "load_config", lambda: small)
    prepare_dlbs.main()
    _, ids, _ = load_prepared(tmp_path / "dlbs", False, "brain")
    left = pd.read_csv(tmp_path / "dlbs/left_out.csv").set_index("scan")["reason"]
    assert ids == ["sub-1"] and list(left.index) == ["sub-2", "sub-3", "sub-4"]
    assert left["sub-2"] == "no scan" and left["sub-3"] == "no age" and "original study had 464" in capsys.readouterr().out
