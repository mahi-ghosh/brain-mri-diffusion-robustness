"""Load the pretrained AutoDDPM and turn images into anomaly maps.

Only the U-Net is learned by AutoDDPM, so only the U-Net gets damaged. The LPIPS
network that compares images is a fixed measuring tool and always stays intact.
"""
import hashlib
import os
import sys
from pathlib import Path

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")  # needed for repeatable GPU maths

import numpy as np
import torch

from .config import REPO_ROOT

THIRD_PARTY = REPO_ROOT / "third_party" / "autoDDPM"


def load_model(cfg, device="cuda"):
    """Build AutoDDPM and load every pretrained weight (strict: any mismatch is an error)."""
    m = cfg["model"]
    weights = REPO_ROOT / m["weights"]
    if not weights.exists():
        raise FileNotFoundError(f"Missing {weights}; see README for where to get the weights")
    os.environ["TORCH_HOME"] = str(REPO_ROOT / m["torch_home"])
    os.environ["LPIPS_WEIGHTS"] = str(REPO_ROOT / m["lpips_weights"])
    if str(THIRD_PARTY) not in sys.path:
        sys.path.insert(0, str(THIRD_PARTY))
    from model_zoo.ddpm import DDPM

    model = DDPM(
        num_channels=(128, 256, 256), attention_levels=(False, True, True),
        num_res_blocks=1, num_head_channels=256, method="autoDDPM",
        noise_level_recon=m["noise_level_recon"], noise_level_inpaint=m["noise_level_inpaint"],
        resample_steps=m["resample_steps"], masking_threshold=m["masking_threshold"],
    )
    # weights_only=True refuses to run any code hidden inside the downloaded file
    checkpoint = torch.load(weights, map_location="cpu", weights_only=True)
    model.load_state_dict(checkpoint["model_weights"], strict=True)
    model = model.to(device).eval()
    # The original scheduler starts on the CPU and moves itself to the GPU part-way through the first
    # run. That changes rounding, so run 1 differed slightly from run 2. Moving it now fixes this.
    for scheduler in (model.train_scheduler, model.inference_scheduler):
        for name in ("betas", "alphas", "alphas_cumprod"):
            setattr(scheduler, name, getattr(scheduler, name).to(device))
    return model


def _fingerprint(model, seed, batch_size):
    """A short code for everything except the images that decides the output, so stale files are never reused."""
    h = hashlib.sha256()
    for name, tensor in model.unet.state_dict().items():
        h.update(name.encode() + tensor.cpu().numpy().tobytes())
    h.update(repr((seed, batch_size, model.noise_level_recon, model.noise_level_inpaint, model.resample_steps,
                   float(model.masking_threshold))).encode())
    return h


def anomaly_maps(model, images, seed, batch_size, return_details=False, cache_dir=None, before_batch=None):
    """Run AutoDDPM on images [n, H, W] in [0, 1]; return anomaly maps [n, H, W].

    The random seed is reset before each batch. So as long as image order and batch size stay the
    same, every damaged model sees exactly the same random noise as the undamaged one, and any
    change in the result comes from the damage.

    cache_dir: save each finished batch there, so a long run can be stopped and continued.
    before_batch: called before each new batch, e.g. to check the GPU temperature and free disk space.
    """
    # Extra safety: make PyTorch raise an error if an operation cannot be repeated exactly.
    torch.use_deterministic_algorithms(True)
    device = next(model.parameters()).device
    maps, details = [], []
    base = _fingerprint(model, seed, batch_size) if cache_dir else None
    for start in range(0, len(images), batch_size):
        batch = torch.as_tensor(np.asarray(images[start:start + batch_size]), dtype=torch.float32)
        saved = None
        if cache_dir:
            code = base.copy()
            code.update(batch.numpy().tobytes() + str(start).encode())
            saved = Path(cache_dir) / f"{start:05d}_{code.hexdigest()[:16]}.npz"
            if saved.exists():
                stored = np.load(saved)
                maps.append(stored["map"])
                details.append({k: stored[k] for k in stored.files if k != "map"})
                continue
        if before_batch:
            before_batch()
        torch.manual_seed(seed * 1_000_003 + start)
        out, _, extra = model.get_anomaly(batch[:, None].to(device), noise_level=model.noise_level_recon)
        maps.append(out[:, 0].astype(np.float32))
        details.append({k: v[:, 0].float().cpu().numpy() for k, v in extra.items()})
        if saved:
            saved.parent.mkdir(parents=True, exist_ok=True)
            partial = saved.with_suffix(".tmp")
            with open(partial, "wb") as f:
                np.savez_compressed(f, map=maps[-1], **details[-1])
            os.replace(partial, saved)
    maps = np.concatenate(maps).astype(np.float32)
    if not return_details:
        return maps
    return maps, {k: np.concatenate([d[k] for d in details]) for k in details[0]}
