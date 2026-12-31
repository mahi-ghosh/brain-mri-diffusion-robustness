"""Three ways to damage a copy of the model's weights.

Each function takes a dict {name: tensor} and returns a NEW dict; the originals are never changed.
Only "target" tensors are damaged: weight matrices and convolution kernels (2 or more dimensions).
Biases and normalisation layers are left alone, as is common in quantization and pruning.
"""
import torch


def target_names(weights, min_ndim=2):
    return [n for n, w in weights.items() if w.is_floating_point() and w.ndim >= min_ndim]


def quantize(weights, bits, min_ndim=2):
    """Round weights to a coarse grid, then store them as ordinary floats again ("simulated").

    symmetric: the grid is centred on 0, with whole numbers from -qmax to +qmax
    uniform: grid points are evenly spaced
    per-channel: each output channel (first dimension) gets its own spacing
    """
    if bits < 2:
        raise ValueError("symmetric quantization needs at least 2 bits")
    qmax = 2 ** (bits - 1) - 1
    out = dict(weights)
    for name in target_names(weights, min_ndim):
        w = weights[name]
        biggest = w.abs().amax(dim=tuple(range(1, w.ndim)), keepdim=True)
        step = torch.where(biggest > 0, biggest / qmax, torch.ones_like(biggest))
        out[name] = torch.clamp(torch.round(w / step), -qmax, qmax) * step
    return out


def prune(weights, percent, min_ndim=2):
    """Set the smallest weights to zero. "Global": all target tensors compete in a single ranking,
    so some layers can lose far more than others."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    names = target_names(weights, min_ndim)
    flat = torch.cat([weights[n].abs().flatten() for n in names])
    keep = torch.ones(flat.numel(), dtype=torch.bool, device=flat.device)
    keep[torch.argsort(flat, stable=True)[:round(flat.numel() * percent / 100)]] = False
    out, start = dict(weights), 0
    for n in names:
        w = weights[n]
        out[n] = w * keep[start:start + w.numel()].view_as(w)
        start += w.numel()
    return out


def add_noise(weights, fraction, seed, min_ndim=2):
    """Add Gaussian noise whose size is `fraction` of each tensor's own standard deviation.

    With one seed, every level uses the same noise pattern at a different size, so levels compare fairly.
    """
    if fraction < 0:
        raise ValueError("fraction must not be negative")
    gen = torch.Generator().manual_seed(seed)
    out = dict(weights)
    for name in target_names(weights, min_ndim):
        w = weights[name]
        noise = torch.randn(w.shape, generator=gen, dtype=w.dtype).to(w.device)
        out[name] = w + fraction * w.std() * noise
    return out


def damage_plan(cfg):
    """List every experiment in the config as (kind, level, damage_seed), undamaged model first."""
    d = cfg["damage"]
    plan = [("none", 0, 0)]
    plan += [("quantization", b, 0) for b in d["quantization_bits"]]
    plan += [("pruning", p, 0) for p in d["pruning_percent"]]
    plan += [("noise", f, s) for s in cfg["seeds"]["damage"] for f in d["noise_std_fraction"]]
    return plan


def apply_damage(weights, kind, level, seed=0, min_ndim=2):
    if kind == "none":
        return dict(weights)
    if kind == "quantization":
        return quantize(weights, level, min_ndim)
    if kind == "pruning":
        return prune(weights, level, min_ndim)
    if kind == "noise":
        return add_noise(weights, level, seed, min_ndim)
    raise ValueError(f"unknown damage kind: {kind}")


def relative_change(before, after, min_ndim=2):
    """One damage size that means the same for every damage type: size of the change / size of the original weights,
    over all targeted weights together (square root of the summed squares). 0 = untouched; 1 = all weights set to zero."""
    names = target_names(before, min_ndim)
    change = sum(((after[n].double() - before[n].double()) ** 2).sum().item() for n in names)
    return (change / sum((before[n].double() ** 2).sum().item() for n in names)) ** 0.5


def damage_check(before, after, min_ndim=2):
    """Measure what the damage really did, one row per damaged tensor."""
    rows = []
    for name in target_names(before, min_ndim):
        w, v = before[name].float(), after[name].float()
        std, change = w.std().item(), v - w
        per_channel = [torch.unique(c).numel() for c in v.flatten(1)]
        rows.append({"tensor": name, "weights": w.numel(), "zero_before": int((w == 0).sum()), "zero_after": int((v == 0).sum()),
                     "relative_change": (change.norm() / w.norm()).item() if w.any() else float("nan"),
                     "std": std, "change_over_std": change.std().item() / std if std else float("nan"),
                     "largest_change_over_std": change.abs().max().item() / std if std else float("nan"),
                     "most_values_in_a_channel": max(per_channel)})
    return rows
