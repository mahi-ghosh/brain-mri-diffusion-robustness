"""Choose the anomaly threshold from HEALTHY scans only. A pixel is flagged when map > threshold.

No function here accepts a lesion mask, so masks cannot influence a threshold by accident.
"""
import math

import numpy as np

from .atlas import model_brain_oval


def foreground(images, min_intensity):
    """Pixels that are not background, judged from the image's own brightness. Includes scalp and skull."""
    return np.asarray(images) > min_intensity


def counted_pixels(images, cfg):
    """{name: which pixels count}, used both to set thresholds and to count false alarms.

    brain_oval (main analysis): every pixel inside one fixed oval, the same for every scan.
    whole_image (secondary): every pixel brighter than a small limit, scalp and skull included.
    """
    images = np.asarray(images)
    size = images.shape[-1]
    if images.shape[-2] != size:
        raise ValueError("slices must be square")
    choices = {"brain_oval": lambda: np.broadcast_to(model_brain_oval(cfg["atlas"], size), images.shape),
               "whole_image": lambda: foreground(images, cfg["thresholds"]["foreground_intensity"])}
    return {name: choices[name]() for name in cfg["thresholds"]["counting"]}


def voxel_fpr_threshold(healthy_maps, healthy_foreground, fpr):
    """Threshold that flags at most a share `fpr` of healthy brain pixels."""
    if not 0 < fpr < 1:
        raise ValueError("fpr must be between 0 and 1")
    values = np.asarray(healthy_maps)[np.asarray(healthy_foreground, dtype=bool)]
    if values.size == 0:
        raise ValueError("no brain pixels found in the healthy scans")
    # "higher" picks a real observed value and never exceeds the allowed share
    return float(np.quantile(values, 1 - fpr, method="higher"))


def conformal_rank(n, alpha):
    """k = ceil((n + 1) * (1 - alpha)). Rounding first stops 19.000000000000004 from becoming 20."""
    if not 0 < alpha < 1:
        raise ValueError("alpha must be between 0 and 1")
    return math.ceil(round((n + 1) * (1 - alpha), 9))


def slice_conformal_threshold(healthy_maps, healthy_foreground, alpha):
    """Use the k-th smallest of the healthy slices' highest scores.

    If new healthy slices resemble the calibration slices, at most a share `alpha` of them will have
    any flagged pixel. If there are too few scans (k > n) no finite threshold can promise that, so we
    return infinity (nothing is flagged) instead of a number that looks valid but is not.
    """
    maps = np.where(healthy_foreground, healthy_maps, -np.inf)
    maxima = np.sort(maps.reshape(len(maps), -1).max(axis=1))
    k = conformal_rank(len(maxima), alpha)
    return float("inf") if k > len(maxima) else float(maxima[k - 1])


def calibrate(healthy_maps, healthy_images, cfg):
    """Return {(counting, rule): threshold} for one model."""
    t, out = cfg["thresholds"], {}
    for counting, counted in counted_pixels(healthy_images, cfg).items():
        out[counting, "voxel_fpr"] = voxel_fpr_threshold(healthy_maps, counted, t["voxel_fpr"])
        out[counting, "slice_conformal"] = slice_conformal_threshold(healthy_maps, counted, t["slice_alpha"])
    return out
