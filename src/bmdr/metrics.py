"""Scoring. This is the only module that is allowed to look at lesion masks."""
import numpy as np
from scipy.ndimage import label

EIGHT_CONNECTED = np.ones((3, 3), dtype=int)  # pixels touching at a corner belong together


def size_bin(size, edges, names):
    """edges [71, 570] gives: small < 71 <= medium < 570 <= large."""
    if len(names) != len(edges) + 1:
        raise ValueError("need exactly one more bin name than bin edges")
    return names[int(np.searchsorted(edges, size, side="right"))]


def score_lesions(flagged, mask, min_overlap, edges, names):
    """One result per separate lesion in a slice: its size, the share flagged, and if it was detected."""
    if flagged.shape != mask.shape:
        raise ValueError("flagged map and lesion mask have different shapes")
    labels, n = label(np.asarray(mask, dtype=bool), structure=EIGHT_CONNECTED)
    rows = []
    for i in range(1, n + 1):
        lesion = labels == i
        size, hit = int(lesion.sum()), int(np.count_nonzero(flagged & lesion))
        rows.append({"lesion": i, "size_px": size, "size_bin": size_bin(size, edges, names),
                     "overlap": hit / size,
                     # at least one pixel must be flagged; the tiny margin absorbs rounding error
                     "detected": hit > 0 and hit >= min_overlap * size - 1e-9})
    return rows


def score_slice(flagged, counted, mask=None):
    """False alarms: flagged counted pixels outside any lesion, as pixels and as separate blobs."""
    healthy = np.asarray(counted, dtype=bool)
    if mask is not None:
        healthy = healthy & ~np.asarray(mask, dtype=bool)
    false_pixels = flagged & healthy
    return {"false_px": int(false_pixels.sum()), "healthy_px": int(healthy.sum()),
            "false_blobs": int(label(false_pixels, structure=EIGHT_CONNECTED)[1]),
            "any_flag": bool(false_pixels.any())}


def flip(baseline, damaged):
    """Compare one yes/no decision with the undamaged model's decision."""
    if bool(baseline) == bool(damaged):
        return "same"
    return "lost" if baseline else "gained"
