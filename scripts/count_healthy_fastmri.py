"""Count healthy fastMRI brain scans that AutoDDPM did not train on.

fastMRI+ marks healthy scans "Normal for age" or "Normal variant"; a reviewed scan with no label also counts."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT
from bmdr.splits import published_heldout_ids, scan_id, training_ids

folder = REPO_ROOT / "data" / "fastmri_plus"
reviewed = {scan_id(x) for x in (folder / "brain_file_list.csv").read_text().split()}
notes = pd.read_csv(folder / "brain.csv")
notes["file"] = notes["file"].map(scan_id)
marked = set(notes["file"])
normal = {"Normal for age", "Normal variant"}  # how fastMRI+ marks healthy scans
labels = notes.groupby("file")["label"].agg(set)
healthy = set(labels.index[labels.map(lambda s: s <= normal)]) | (reviewed - marked)
clean = healthy
trained, held = training_ids(), published_heldout_ids()
held45 = held["val"] | held["test"]

print(f"reviewed {len(reviewed)}, healthy {len(clean)}")
print("annotated but not in reviewed list:", len(marked - reviewed))
for kind in ("AXT1", "AXT1PRE", "AXT1POST", "AXT2", "AXFLAIR"):
    r = {i for i in reviewed if f"_{kind}_" in i}
    c = r & clean
    print(f"{kind:9s} reviewed {len(r):4d} | healthy {len(c):4d} | of those trained-on {len(c & trained):3d}, "
          f"held-out 45 {len(c & held45):2d}, EXTRA {len(c - trained - held45):3d}")
t1 = {i for i in reviewed if "_AXT1_" in i}
print("AutoDDPM scans missing from reviewed list:", len({i for i in trained | held45 if 'AXT1' in i} - reviewed))
print("extra healthy T1 scans:", sorted({i for i in clean if "_AXT1_" in i} - trained - held45))
