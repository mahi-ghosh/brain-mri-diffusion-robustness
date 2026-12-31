"""Bring healthy scans into the same space as ATLAS R2.0: even out brightness, then a linear alignment.

ATLAS did the same steps with the MINC tools; here ANTs is used, so the result is close but not identical.
Only whole-head linear moves are used (shift, turn, scale, shear), so no brain is warped into a "normal" shape.
"""
import os

os.environ.setdefault("ITK_GLOBAL_DEFAULT_NUMBER_OF_THREADS", "1")  # one thread each, so results repeat exactly

import ants
import numpy as np


def align_to_template(scan_path, template_path, cfg):
    """Return (aligned volume, blank value, quality score, 4x4-style parameters of the linear move)."""
    if cfg["seed"] == 0:
        raise ValueError("align seed must not be 0: ANTs reads 0 as 'different every time'")
    template = ants.image_read(str(template_path))
    scan = ants.image_read(str(scan_path))
    blank = scan.new_image_like((scan.numpy() == scan.numpy().min()).astype(np.float32))
    head = scan.new_image_like((scan.numpy() > scan.numpy().mean()).astype(np.float32))  # ignore the noisy background
    corrected = ants.n4_bias_field_correction(
        scan, mask=head, shrink_factor=cfg["n4_shrink"],
        convergence={"iters": list(cfg["n4_iterations"]), "tol": float(cfg["n4_tolerance"])})
    # Work out the move on small copies (much faster), then apply it to the full-size scan.
    ants.config.set_ants_deterministic(on=True, seed_value=cfg["seed"])
    small = [ants.resample_image(i, (cfg["estimate_mm"],) * 3, use_voxels=False, interp_type=0) for i in (template, corrected)]
    move = ants.registration(*small, type_of_transform="Affine", aff_metric="mattes")
    apply = {"fixed": template, "transformlist": move["fwdtransforms"], "interpolator": "linear"}
    out = ants.apply_transforms(moving=corrected, **apply).numpy().astype(np.float32)
    covered = ants.apply_transforms(moving=scan.new_image_like(np.ones(scan.shape, np.float32)), **apply).numpy()
    # Defacing left patches of one exact value. Moving the image blurs their edges, so the patches are moved too and
    # set back to one exact lowest value. The defacing rule in atlas.py relies on this.
    blanked = ants.apply_transforms(moving=blank, **apply).numpy()
    out = np.maximum(out, 0)
    out[(blanked >= 0.5) | (covered < 0.5)] = 0
    t = template.numpy()
    inside = t > np.percentile(t, 60)
    score = float(np.corrcoef(out[inside], t[inside])[0, 1])
    params = ants.read_transform(move["fwdtransforms"][0]).parameters
    for f in set(move["fwdtransforms"]) | set(move["invtransforms"]):
        if os.path.exists(f):
            os.remove(f)  # temporary files ANTs made for this scan
    return out, 0.0, score, [float(p) for p in params]
