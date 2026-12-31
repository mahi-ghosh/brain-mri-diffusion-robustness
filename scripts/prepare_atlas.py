"""Read the ATLAS R2.0 archive once and save the slices the study needs. The archive is not unpacked.

Does NOT run the model. Writes to data/processed/atlas_r2.0/ (ignored by git):
  images.npz  the 128x128 slices of the public training scans, in both brightness scalings
  masks.npz   their lesion masks, in a separate file because masks are only for scoring
  scans.csv   one row per scan: defacing damage, and whether the scan is excluded
  left_out.csv  scans that could not be used, and why

The dataset may change over time. A scan that is missing, unreadable, without a mask or in another space is left out with a warning.
The original study had 655 scans; another number is only reported. Results then differ from the original ones.
"""
import re
import sys
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.atlas import (SCALINGS, axial_slice, defacing_damage, is_damaged, model_input, model_mask,  # noqa: E402
                        read_volume, save_images, scale_factor)
from bmdr.config import REPO_ROOT, load_config  # noqa: E402

WANTED = re.compile(r"/Training/.*/(sub-r\d+s\d+)_ses-1_space-MNI152NLin2009aSym_(T1w|label-L_desc-T1lesion_mask)\.nii\.gz$")


def main():
    cfg = load_config()
    a, size = cfg["atlas"], cfg["model"]["image_size"]
    images, masks, rows, left_out, start = {}, {}, {}, {}, time.time()

    def read(scan, kind, data):
        try:
            handle(scan, kind, data)
        except Exception as error:  # one bad file must not stop the rest
            left_out[scan] = f"{kind}: {type(error).__name__}: {error}"

    def handle(scan, kind, data):
        volume, affine = read_volume(data)
        if list(volume.shape) != a["expected_shape"] or not np.allclose(affine[:3, 3], a["expected_origin"], atol=0.01):
            raise ValueError("not in the expected space")
        part = axial_slice(volume, a)
        if kind != "T1w":
            masks[scan] = model_mask(part, size)
            return
        area = defacing_damage(part, volume.min(), a)
        images[scan] = {s: model_input(part, a, s, size) for s in SCALINGS}
        slope, _ = scale_factor(data)
        rows[scan] = {"scan": scan, "has_scale_factor": slope is not None, "blank_in_brain_mm2": area,
                      "excluded": is_damaged(area, a), "reason": "defacing cut into the brain" if is_damaged(area, a) else ""}

    jobs = []
    with ThreadPoolExecutor(6) as pool, tarfile.open(REPO_ROOT / a["archive"], "r|gz", bufsize=1 << 20) as tar:
        for member in tar:
            found = WANTED.search(member.name)
            if found:
                jobs.append(pool.submit(read, found[1], found[2], tar.extractfile(member).read()))
                while sum(not j.done() for j in jobs[-20:]) >= 14:  # keep memory use low
                    time.sleep(0.005)
        for j in jobs:
            j.result()
    for scan in set(images) ^ set(masks):
        left_out.setdefault(scan, "no lesion mask" if scan in images else "no image")
    ids = sorted((set(images) & set(masks)) - set(left_out))
    for scan, why in sorted(left_out.items()):
        print(f"WARNING: {scan} left out: {why}")
    if not ids:
        raise SystemExit("no usable scan was found in the archive")
    if len(ids) != a["expected_scans"]:
        print(f"WARNING: {len(ids)} usable scans; the original study had {a['expected_scans']}. Results will differ from the original ones.")
    out = REPO_ROOT / a["prepared_dir"]
    out.mkdir(parents=True, exist_ok=True)
    save_images(out / "images.npz", ids, {s: [images[i][s] for i in ids] for s in SCALINGS})
    np.savez_compressed(out / "masks.npz", ids=ids, masks=np.stack([masks[i] for i in ids]))
    table = pd.DataFrame([rows[i] for i in ids])
    table.to_csv(out / "scans.csv", index=False)
    pd.DataFrame(sorted(left_out.items()), columns=["scan", "reason"]).to_csv(out / "left_out.csv", index=False)
    print(f"{len(ids)} scans, {int(table.has_scale_factor.sum())} with a brightness scale factor, "
          f"{int(table.excluded.sum())} excluded, {time.time() - start:.0f} s")
    print(table[table.blank_in_brain_mm2 > 0].sort_values("blank_in_brain_mm2", ascending=False).to_string(index=False))


if __name__ == "__main__":
    main()
