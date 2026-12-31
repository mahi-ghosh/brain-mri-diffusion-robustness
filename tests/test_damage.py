import pytest
import torch

from bmdr.damage import add_noise, apply_damage, damage_plan, prune, quantize
from bmdr.config import load_config


@pytest.fixture
def weights():
    g = torch.Generator().manual_seed(0)
    return {"conv.weight": torch.randn(4, 3, 3, 3, generator=g), "lin.weight": torch.randn(5, 7, generator=g) * 10,
            "norm.weight": torch.ones(4), "lin.bias": torch.randn(5, generator=g)}


@pytest.mark.parametrize("kind,level", [("quantization", 3), ("pruning", 50), ("noise", 0.3)])
def test_originals_biases_and_norms_untouched(weights, kind, level):
    before = {k: v.clone() for k, v in weights.items()}
    out = apply_damage(weights, kind, level)
    assert all(torch.equal(weights[k], before[k]) for k in weights)
    assert torch.equal(out["norm.weight"], before["norm.weight"]) and torch.equal(out["lin.bias"], before["lin.bias"])
    assert not torch.equal(out["conv.weight"], before["conv.weight"])


def test_quantize_known_answer():
    w = {"w": torch.tensor([[1.0, 0.5, -0.1, -1.0], [30.0, 11.0, 0.0, -14.0]])}  # 3 bits: step = max / 3
    want = torch.tensor([[1.0, 2 / 3, 0.0, -1.0], [30.0, 10.0, 0.0, -10.0]])
    assert torch.allclose(quantize(w, 3)["w"], want)


@pytest.mark.parametrize("bits", [8, 6, 4, 3])
def test_quantize_levels_error_and_symmetry(weights, bits):
    out = quantize(weights, bits)["lin.weight"]
    for old, new in zip(weights["lin.weight"], out):
        step = old.abs().max() / (2 ** (bits - 1) - 1)
        assert (old - new).abs().max() <= step / 2 + 1e-5
        assert len(new.unique()) <= 2 ** bits - 1
    assert torch.allclose(quantize({"w": -weights["lin.weight"]}, bits)["w"], -out)


def test_quantize_all_zero_channel():
    assert torch.equal(quantize({"w": torch.zeros(2, 3)}, 4)["w"], torch.zeros(2, 3))


@pytest.mark.parametrize("percent", [0, 10, 30, 50, 70, 100])
def test_prune_exact_count_and_smallest_first(weights, percent):
    out = prune(weights, percent)
    old = torch.cat([weights[n].flatten() for n in ("conv.weight", "lin.weight")])
    new = torch.cat([out[n].flatten() for n in ("conv.weight", "lin.weight")])
    gone = new == 0
    assert gone.sum() == round(old.numel() * percent / 100)
    assert torch.equal(new[~gone], old[~gone])
    if 0 < percent < 100:
        assert old[gone].abs().max() <= old[~gone].abs().min()


def test_prune_is_global_not_per_layer():
    out = prune({"small": torch.full((2, 2), 0.1), "big": torch.full((2, 2), 9.0)}, 50)
    assert out["small"].count_nonzero() == 0 and out["big"].count_nonzero() == 4


def test_prune_exact_with_ties():
    assert prune({"w": torch.ones(10, 10)}, 30)["w"].count_nonzero() == 70


def test_noise_size_and_seed():
    w = {"a": torch.randn(300, 300, generator=torch.Generator().manual_seed(1)) * 5}
    d1, d2 = add_noise(w, 0.1, 0)["a"] - w["a"], add_noise(w, 0.3, 0)["a"] - w["a"]
    assert d1.std() / w["a"].std() == pytest.approx(0.1, rel=0.02)
    assert torch.allclose(d2, 3 * d1, atol=1e-4)
    assert torch.equal(add_noise(w, 0.1, 0)["a"], add_noise(w, 0.1, 0)["a"])
    assert not torch.equal(add_noise(w, 0.1, 0)["a"], add_noise(w, 0.1, 1)["a"])


def test_plan_follows_config():
    plan = damage_plan(load_config())
    assert plan[0][0] == "none" and len(plan) == 13


def test_bad_values_rejected(weights):
    for call in (lambda: quantize(weights, 1), lambda: prune(weights, 101), lambda: add_noise(weights, -1, 0),
                 lambda: apply_damage(weights, "typo", 1)):
        with pytest.raises(ValueError):
            call()
