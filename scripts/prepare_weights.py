"""One-time step: unpack the AutoDDPM weights and convert LPIPS's old-format file, checking both.

Old PyTorch files are "pickles", which can run code when opened. So before opening one we list every
Python object it asks for, without running anything, and refuse the file if anything is unexpected.
Only the AutoDDPM weights must match their recorded checksum. A different SqueezeNet file only gives a warning.
"""
import hashlib
import pickletools
import shutil
import sys
import zipfile
from importlib.util import find_spec
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT

SHA256 = {  # recorded when the files were first downloaded (2026-12-22)
    "autoddpm_download/latest_model.pt.zip": "fa383050b5eb3098f0d6ce511b4f0a8ed6f6d56ee980b981458414505f1bc608",
    "torch_home/hub/checkpoints/squeezenet1_1-b8a52dc0.pth": "b8a52dc049b60e4b6ab68ad0df457362afab8b6304b2febdc1650a5dab4d7e7b",
}
ALLOWED = {"collections OrderedDict", "torch._utils _rebuild_tensor", "torch._utils _rebuild_tensor_v2",
           "torch._utils _rebuild_parameter", "torch FloatStorage"}


def pickle_imports(path):
    """List objects requested by an old-format file (5 pickles in a row) without executing it."""
    found = set()
    with open(path, "rb") as f:
        for _ in range(5):
            for op, arg, _ in pickletools.genops(f):
                if op.name == "GLOBAL":
                    found.add(arg)
                elif op.name in ("STACK_GLOBAL", "INST", "EXT1", "EXT2", "EXT4"):
                    found.add(f"unexpected opcode {op.name}")
    return found


def main():
    w = REPO_ROOT / "weights"
    for name, want in SHA256.items():
        got = hashlib.sha256((w / name).read_bytes()).hexdigest()
        if got == want:
            print("hash ok:", name)
        elif name.startswith("autoddpm"):
            sys.exit(f"{name}: file differs from the one this project was built with ({got})")
        else:
            print(f"WARNING: {name} differs from the one this project was built with ({got}); results may differ slightly")

    out = w / "autoddpm" / "latest_model.pt"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(w / "autoddpm_download/latest_model.pt.zip") as z:
            with z.open("latest_model.pt") as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)

    old = Path(find_spec("lpips").origin).parent / "weights" / "v0.1" / "squeeze.pth"
    asks_for = pickle_imports(old)
    print("LPIPS file asks for:", sorted(asks_for))
    if not asks_for <= ALLOWED:
        sys.exit("LPIPS file asks for something unexpected; not opening it")
    state = torch.load(old, map_location="cpu", weights_only=False)
    new = w / "lpips" / "squeeze_v0.1.pth"
    new.parent.mkdir(exist_ok=True)
    torch.save(state, new)
    check = torch.load(new, weights_only=True)
    assert all(torch.equal(check[k], state[k]) for k in state)
    print("converted LPIPS weights:", {k: tuple(v.shape) for k, v in check.items()})


if __name__ == "__main__":
    main()
