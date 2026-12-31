"""GPU gate: prove PyTorch can really compute on this GPU. Exits with code 1 on failure."""
import sys
import torch


def main() -> int:
    print("torch", torch.__version__, "| built for CUDA", torch.version.cuda)
    if not torch.cuda.is_available():
        print("GATE FAILED: torch.cuda.is_available() is False")
        return 1
    print("device:", torch.cuda.get_device_name(0))
    a, b = torch.randn(2, 2048, 2048, generator=torch.Generator().manual_seed(0)).unbind(0)
    gpu = (a.cuda() @ b.cuda()).cpu()
    err = (gpu - a @ b).abs().max().item()
    free, total = torch.cuda.mem_get_info()
    print(f"2048x2048 matmul: largest GPU-vs-CPU difference {err:.2e}")
    print(f"VRAM free {free / 2**20:.0f} MiB of {total / 2**20:.0f} MiB")
    ok = err < 1e-2
    print("GATE PASSED" if ok else "GATE FAILED: GPU result disagrees with CPU")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
