"""Turn ATLAS R2.0 scans into the 128x128 slices AutoDDPM expects, and spot defacing damage.

Privacy: this module only ever returns the horizontal (axial) slice through the middle of the brain,
which does not show the face. Do not add side views: some ATLAS faces were not fully removed.
"""
import gzip
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd
import torch
from scipy import ndimage
from torchvision.transforms.functional import resize


def read_volume(data: bytes):
    """Read a .nii.gz file held in memory. get_fdata applies the brightness scale factor some files store."""
    img = nib.Nifti1Image.from_bytes(gzip.decompress(data))
    volume = np.asarray(img.get_fdata(dtype=np.float32))
    if not np.isfinite(volume).all():
        raise ValueError("image contains values that are not numbers")
    return volume, img.affine


def scale_factor(data: bytes):
    """The (slope, intercept) stored in the file, or (None, None) if there is none to apply."""
    stored = nib.Nifti1Image.from_bytes(gzip.decompress(data)).dataobj  # nibabel clears the header's own copy
    return (None, None) if (stored.slope, stored.inter) == (1, 0) else (float(stored.slope), float(stored.inter))


def axial_slice(volume, cfg):
    return volume[:, :, cfg["slice_index"]]


def _pad_and_resize(img, size):
    """Turn front-of-head up, pad to a square, and shrink: the same steps as AutoDDPM's own loader."""
    img = np.flipud(img.T)
    h, w = img.shape
    top, left = (max(h, w) - h) // 2, (max(h, w) - w) // 2
    square = np.full((max(h, w),) * 2, img.min(), dtype=np.float32)
    square[top:top + h, left:left + w] = img
    return resize(torch.from_numpy(square)[None], [size, size], antialias=True)[0].numpy()


SCALINGS = ("brain", "slice")


def model_input(slice2d, cfg, scaling, size=128):
    """Brightness to [0, 1] using a 98th percentile, then 128x128. The same rule is used for ATLAS and healthy scans.

    scaling "brain": percentile inside the fixed brain oval (main analysis, docs/DECISIONS.md entry 1).
    scaling "slice": percentile of the whole slice (as in the AutoDDPM paper, for comparison).
    """
    if scaling not in SCALINGS:
        raise ValueError(f"unknown scaling {scaling!r}")
    low = slice2d.min()
    pixels = slice2d[brain_ellipse(slice2d.shape, cfg)] if scaling == "brain" else slice2d
    top = np.percentile(pixels, cfg["intensity_percentile"])
    if top <= low:
        raise ValueError("slice is empty")
    return np.clip(_pad_and_resize(np.clip((slice2d - low) / (top - low), 0, 1), size), 0, 1)


def model_mask(mask2d, size=128):
    """Lesion mask on the same 128x128 grid. A pixel counts if at least half of it is lesion."""
    return _pad_and_resize((mask2d > 0).astype(np.float32), size) >= 0.5


def brain_ellipse(shape, cfg):
    """A fixed oval covering the brain on this slice. All scans share one space (MNI), so one oval fits all."""
    (cx, cy), (rx, ry) = cfg["defacing"]["brain_centre"], cfg["defacing"]["brain_radii"]
    x, y = np.mgrid[:shape[0], :shape[1]]
    return ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1


def model_brain_oval(cfg, size=128):
    """The same fixed oval on the 128x128 grid. A pixel is inside if at least half of it is."""
    return _pad_and_resize(brain_ellipse(cfg["expected_shape"][:2], cfg).astype(np.float32), size) >= 0.5


def defacing_damage(slice2d, blank_value, cfg):
    """Largest solid blank patch (mm2, 1 mm pixels) inside the brain oval. Uses the image only, never a lesion mask.

    Defacing tools overwrite voxels with one exact value, the lowest in the scan. Real tissue, fluid and old
    strokes are dark but noisy, so they do not form solid patches of exactly that value.
    """
    blank = slice2d == blank_value
    width = cfg["defacing"]["min_solid_width"]
    solid = ndimage.binary_opening(blank, np.ones((width, width)))
    labels, n = ndimage.label(solid & brain_ellipse(slice2d.shape, cfg))
    return int(np.bincount(labels.ravel())[1:].max()) if n else 0


def is_damaged(area, cfg):
    return area >= cfg["defacing"]["exclude_area_mm2"]


def save_images(path, ids, images):
    """images: {scaling: list of slices}. Both scalings go in one file, under separate names."""
    np.savez_compressed(path, ids=ids, **{f"images_{s}": np.stack(images[s]) for s in SCALINGS})


def load_prepared(folder, with_masks, scaling):
    """Return (images, scan IDs, masks or None) for every scan that is not excluded. Run the prepare script first.

    scaling has no default, so the choice is always visible where the images are loaded.
    """
    if scaling not in SCALINGS:
        raise ValueError(f"unknown scaling {scaling!r}")
    folder = Path(folder)
    table = pd.read_csv(folder / "scans.csv")
    data = np.load(folder / "images.npz")
    if list(table["scan"]) != list(data["ids"]):
        raise ValueError("scans.csv and images.npz do not match; run prepare_atlas.py again")
    keep = ~table["excluded"].to_numpy(bool)
    masks = None
    if with_masks:
        stored = np.load(folder / "masks.npz")
        if list(stored["ids"]) != list(data["ids"]):
            raise ValueError("masks.npz and images.npz do not match; run prepare_atlas.py again")
        masks = stored["masks"][keep]
    return data[f"images_{scaling}"][keep], list(table["scan"][keep]), masks
