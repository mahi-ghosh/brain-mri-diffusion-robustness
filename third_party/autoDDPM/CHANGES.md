# Changes to the AutoDDPM code

Source: https://github.com/ci-ber/autoDDPM, commit `642b0515f2378f5a15d817ac236693b90a98b913` (GPL-3.0).
Only the files needed for inference were copied. Changed lines are marked `CHANGED` in the code.

1. **MONAI removed** (`net_utils/diffusion_unet.py`, new `net_utils/monai_lite.py`). MONAI 1.6.2 does not import on
   PyTorch 2.16. The four small helpers used were re-written. Check: with the pretrained weights and the same
   input, the original U-Net on real MONAI and this copy gave identical output (maximum difference 0.0).
2. **Crash fixed** (`model_zoo/ddpm.py`). With the published setting `masking_threshold: 0.13` the original stops
   with `TypeError: 'float' object is not subscriptable`. The number is now repeated once per image.
3. **Simplex noise removed** (`net_utils/simplex_noise.py`). AutoDDPM uses Gaussian noise; this drops `numba`.
4. **LPIPS file location** (`model_zoo/ddpm.py`). LPIPS weights come from a file converted to a safe format.
5. **Import removed** (`model_zoo/ddpm.py`). An unused `scipy.ndimage.filters` import that is outdated in SciPy.

One fix is made from outside, in `src/bmdr/model.py`: the noise schedule is moved to the GPU when the model loads.
Originally this happened during the first run, so the first run differed slightly from later runs with the same seed.
