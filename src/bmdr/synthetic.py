"""Fake brain-like slices for testing the code without any patient data.

These are ovals with smooth texture. They are NOT realistic, so detection numbers
measured on them say nothing about real MRI.
"""
import numpy as np
from scipy.ndimage import gaussian_filter


def make_slice(rng, size=128, lesion_radius=None):
    """Return (image in [0, 1], lesion mask). lesion_radius=None gives a healthy slice."""
    yy, xx = np.mgrid[:size, :size].astype(np.float32)
    cy, cx = size / 2 + rng.uniform(-2, 2, size=2)
    ry, rx = size * rng.uniform(0.38, 0.42), size * rng.uniform(0.30, 0.34)
    r = np.sqrt(((yy - cy) / ry) ** 2 + ((xx - cx) / rx) ** 2)
    texture = gaussian_filter(rng.standard_normal((size, size)), 4)
    texture /= np.abs(texture).max()
    img = np.where(r < 1, 0.55 + 0.12 * texture, 0.0)
    img = np.where((r >= 0.90) & (r < 1), 0.85, img)          # bright rim
    img = np.where((np.abs(xx - cx) < 5) & (np.abs(yy - cy) < 14), 0.2, img)  # dark "ventricle"
    mask = np.zeros((size, size), dtype=bool)
    if lesion_radius is not None:
        side = rng.choice([-1, 1])
        ly, lx = cy + rng.uniform(-0.3, 0.3) * ry, cx + side * 0.45 * rx
        mask = ((yy - ly) ** 2 + (xx - lx) ** 2 <= lesion_radius ** 2) & (r < 0.88)
        img = np.where(mask, 0.1, img)                         # dark, like an old stroke on T1w
    img = gaussian_filter(img, 0.6) + rng.normal(0, 0.01, (size, size)) * (r < 1)
    return np.clip(img, 0, 1).astype(np.float32), mask


def make_dataset(n, seed, size=128, lesion_radii=None):
    """Return images [n, H, W] and masks [n, H, W]. lesion_radii is cycled; None means healthy."""
    rng = np.random.default_rng(seed)
    pairs = [make_slice(rng, size, None if lesion_radii is None else lesion_radii[i % len(lesion_radii)])
             for i in range(n)]
    return np.stack([p[0] for p in pairs]), np.stack([p[1] for p in pairs])
