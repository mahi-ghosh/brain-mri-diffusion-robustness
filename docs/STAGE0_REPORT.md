# Stage 0 report (22 December 2026)

No real MRI has been used. Numbers from fake slices only show that the code runs.

## Environment
- RTX 4060 Laptop, 8,188 MiB; driver 616.92 (CUDA 13.4). Python 3.11.15, PyTorch 2.16.0+cu134 in `.venv`.
- **GPU gate passed**: `torch.cuda.is_available()` is True, a 2048x2048 matmul agrees with the CPU (largest difference
  5.2e-4), 7,026 MiB of VRAM free.
- Nothing system-wide was changed.

## Pretrained model
- All 212 weight tensors (18,500,993 numbers) load with an exact name and shape match. The file is `latest_model` from
  epoch 2999, not the `best_model` that the authors' config names.
- Runs on 128x128 input: about 80 s per batch of 8 (10 s per slice), 1.5 GB of VRAM.
- Images the model invents from pure noise show skull and scalp, so it expects heads with skulls.
- Same seed gives identical results. See `third_party/autoDDPM/CHANGES.md` for every code change.

## Which scans were used for training?
The authors' lists answer this: all 581 IXI scans listed, and 131 fastMRI scans. 45 fastMRI scans (15 validation, 30 test)
are in neither training list. The config names the test list as the validation set during training, so those 30 may have
influenced which model was kept. `src/bmdr/splits.py` refuses any training scan.

## What AutoDDPM's design means for this study
1. **Two thresholds, not one.** An internal threshold (0.13) decides which pixels are repainted. Everywhere else the
   anomaly map is exactly 0, so no final threshold can flag it. We record the `reachable` share of each lesion.
2. **A voxel threshold can be 0.** If fewer pixels are repainted than the allowed false-positive share, the quantile is 0.
   This happened in rehearsal at 5%, so the default is now 1%, and the code warns if it happens.
3. **Each image is rescaled** by its own 95th percentile before the internal threshold, so even a healthy slice always has
   some high values.

## Choices made that the brief left open (all in the config)
- Damage applies to weight matrices and kernels, not to biases or normalisation layers.
- Voxel false-positive rate 1%; slice-level alpha 10%; both use brain pixels only (image brightness above 0.05). Superseded on 23 December 2026: see `docs/DECISIONS.md`, entry 2.
- Bins 71 and 570 pixels, applied to each separate lesion. The paper applied them to all lesion pixels in a slice, so
  counts will not match the paper's.

## Open decisions
1. **Healthy scans.** 45 must cover both calibration and false-alarm testing. alpha 10% needs at least 9 calibration
   scans, 5% needs 19.
2. **Mismatch.** Calibrating on fastMRI and testing on ATLAS breaks the conformal assumption that scans are alike, so the
   promised false-alarm rate may not hold on ATLAS. A healthy set prepared like ATLAS would be better.
3. **Internal 0.13 threshold.** We do not know which scans the authors used to choose it. Suggestion: reset it on healthy
   scans with the undamaged model, then keep it fixed for all damaged copies.
4. **Random-seed control.** The undamaged model can flip decisions just from a new noise seed. Suggestion: run it with
   several seeds, so flips from damage can be compared with flips from chance.

## Expected running time
13 models x about 700 slices x 10 s is about 25 hours of GPU time per inference seed.
