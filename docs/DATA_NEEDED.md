# Data for the study

You accept all agreements and place all files yourself. `data/` is ignored by git.

## 0. Where things stand (23 December 2026)
| Data | Role | Status |
|---|---|---|
| ATLAS R2.0, 655 training scans | Lesions | In place |
| Dallas Lifespan (DLBS), 464 healthy people | Thresholds and false alarms | In place, aligned and checked |
| OASIS-1 (SALD as backup) | False-alarm check on another scanner | **You apply for access and download it.** Use OASIS-1 alone: never mix it with OASIS-2 or OASIS-3 (their FAQ advises against it) |
| fastMRI, 47 healthy scans | Optional extra check | Not needed |

DLBS split, people aged 50+: 40 scans to reset the internal 0.13 threshold, 50 to set detection thresholds, at least 59
to measure false alarms.

## Privacy rule
Some ATLAS faces were not fully removed. **No side views or any other image showing a face may go into a report, slide,
figure or anything shared.** Use only the horizontal slice through the middle of the brain, which is all `src/bmdr/atlas.py`
returns. Pictures with side views are kept in `data/private_face_visible/` (ignored by git). Before publishing even a
horizontal slice, check that dataset's own terms.

## 1. DLBS (healthy scans): obtained
- Check first, downloads nothing: `.venv\Scripts\python.exe scripts\download_dlbs.py --check`
- Download, 3.22 GB: `.venv\Scripts\python.exe scripts\download_dlbs.py`. It shows the OpenNeuro agreement and you type
  "I agree". The dataset is CC0: https://openneuro.org/datasets/ds004856
- 465 first-visit T1 scans of 464 people (one person was scanned twice), into `data/dlbs/`.

## ATLAS preparation and exclusions
`scripts/prepare_atlas.py` reads the archive once (about 100 s), without unpacking it or running the model. It applies the
brightness scale factor (17 of the 655 files store one), takes slice 95, scales brightness (two versions, see `docs/DECISIONS.md`) and shrinks to 128x128.

**Defacing rule (uses images only, never lesion masks).** Defacing overwrites pixels with the lowest value in the scan. A
scan is excluded if a solid patch of exactly that value, at least 50 mm2, lies inside a fixed oval over the brain on
slice 95. Settings are in `configs/default.yaml`. The rule was run on all 655 scans: **19 excluded, 636 kept**. Another 8
have a smaller patch (7-46 mm2) at the brain's edge and are kept; `scans.csv` lists every value.
The limit was chosen by looking at the images without the masks.

Of the 636 kept, 431 show a lesion at 128x128. Before exclusion, 456 of 655 show one at full size and 447 after shrinking:
9 lesions are too small to survive.

## If a dataset has changed
No script compares ATLAS or DLBS with a recorded checksum or a fixed number of scans. A scan that is missing, unreadable, without a mask (ATLAS), without
an age (DLBS) or in another space is left out with a warning and listed in `left_out.csv`, beside `scans.csv`. A different number of scans is reported.
The checksums in this file only describe the files the original study used.

**The results then change, also for the scans that stay.** The model's random noise depends on a scan's place in the list, and the healthy groups are drawn at random
from the whole list. With the original data, the prepared slices are identical to the original ones (checked 30 December 2026).

## DLBS alignment (23 December 2026)
`scripts/prepare_dlbs.py` evens out brightness (N4, head only), aligns each scan to the ATLAS template with a linear move,
and saves slice 95. All 464 people are done (52 minutes); 336 are aged 50+. No scan was excluded: no defacing cut reaches a
brain, and the lowest-scoring alignments looked correct by eye. Some scans have the outer edge of the scalp cut off by the
edge of the image. `sub-752` was scanned twice; the repeat is used.

**Brightness: decided 23 December 2026**, before any run on real scans. The main analysis scales by the brain area, for both
groups; the paper's whole-slice scaling is kept for a comparison. Reasons and numbers: `docs/DECISIONS.md`, entry 1.
`images.npz` holds both versions for ATLAS and healthy scans.

## 2. fastMRI+ labels (obtained)
From https://github.com/microsoft/fastmri-plus, folder `Annotations`: `brain.csv` and `brain_file_list.csv`.
Obtained. fastMRI+ marks healthy scans with the label "Normal for age" (or "Normal variant"), not by leaving them out.
`scripts/count_healthy_fastmri.py` counts them: all 45 held-out scans are "Normal for age", and only 2 more healthy
plain-T1 scans exist outside AutoDDPM's lists:
- `file_brain_AXT1_202_2020186.h5` ("Normal for age"), in `brain_multicoil_train_batch_0.tar.xz`
- `file_brain_AXT1_202_2020345.h5` ("Normal variant"), in `brain_multicoil_train_batch_4.tar.xz`

## 3. fastMRI brain: optional, no longer needed
- https://fastmri.med.nyu.edu/ (data sharing agreement). Multi-coil brain **train** and **val** batches, about 100 GB each.
- Only 47 files are needed: the 45 in `docs/fastmri_heldout_files.csv` plus the 2 above. The CSV lists each one and the archive that holds it.
- They are spread over 12 archives (about 1.2 TB), more than drive D: can hold at once. Handle one archive at a time:
  extract only the listed files, then delete the archive.
- Avoid the ordinary test batches: they do not contain finished images (`reconstruction_rss`).

## 4. IXI: not needed
All 581 IXI T1 scans in the authors' list were used for training. (`IXI-T1.tar` is 4.84 GB.)

## Folder layout
```
data/
  atlas_r2.0/      atlas2.tar.gz (obtained; has the skull, see last section)
  atlas_r3.0/      ATLAS_R3.0_preprocessed.tar.gz (obtained; brain-extracted, see section 1)
  atlas_r2.1/      ATLAS_R2.1_preprocessed.tar.gz (obtained; brain-extracted, same images as R3.0)
  dlbs/            healthy scans, from scripts/download_dlbs.py (obtained, all checksums match)
  processed/       slices made by scripts/prepare_atlas.py
  private_face_visible/  never share
  fastmri/         the listed file_brain_AXT1_*.h5 files, all in this one folder
  fastmri_plus/    brain.csv, brain_file_list.csv
```

## What the obtained ATLAS file contains (checked 22 December 2026, read in memory, not extracted)
- `ATLAS_R3.0_preprocessed.tar.gz`, 10.95 GB, sha256 `68ccbbee047d3fadd0c425e67ea4be7be866fecfcaa2204ab1d976c66a6d5a68`.
- Release 3.0, preprocessed: MNI152NLin2009aSym space, 1 mm, 197x233x189, brain-extracted (no skull), values 0-100 in
  the images sampled.
- 1,453 images and 1,453 mask files. One mask is a 0-byte file (`sub-r001s005`); 7 more, all among the 498 new scans, open but mark no lesion.
- Each scan's `metadata.csv` has a column `ATLAS2_DATASET`. "Training" (or "Training_ATLAS2") marks the 655 original
  public training scans.

## ATLAS R2.1 file (checked 23 December 2026, read in memory, not extracted)
- `ATLAS_R2.1_preprocessed.tar.gz`, 7.18 GB, sha256 `0b4f1a6a44760e3a5cf99b16c3764f73bda481ae5e6e298b71c1f36ab0380741`.
- 955 images and 955 masks (655 "Training", 300 "Testing" in `ATLAS2_DATASET`). Brain-extracted, MNI, 1 mm, values 0-100.
- All 955 images and masks are byte-identical to the same scans in the R3.0 file.
- One unusable mask: `sub-r001s005` (0 bytes, a Training scan). Every other mask contains a lesion.

## ATLAS R2.0 file (checked 23 December 2026, read in memory, not extracted)
- `atlas2.tar.gz`, 10.63 GB, sha256 `3d4e76aa847aae3a7a52ce3fcf17b00385a2df3050dee6e462ce5260c907a263`.
- 955 images **with skull**. Faces were removed, but not fully in some scans (e.g. `sub-r038s035`, `sub-r048s002`). `Training/`: 655 images and 655 usable masks. `Testing/`: 300 images, no masks.
- MNI152NLin2009aSym, 1 mm, 197x233x189. 34 images store a scale factor in the header: it must be applied when loading.
- **Do not put R2.1 masks on R2.0 images as they are.** The releases are aligned differently: over 654 shared masks the median
  Dice is 0.70 and the median shift 2.3 mm (5% above 6 mm).
