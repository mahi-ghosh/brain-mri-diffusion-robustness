# Instructions: from setup to the final figures

Run every command from the repository root, in PowerShell, in the order given. The settings are in `configs/`, the rules in `docs/DECISIONS.md`. Git is not needed to run anything.
`data/`, `weights/` and `results/` are ignored by git, so a fresh clone does not contain them.

**Marks**
- **[HOURS, GPU]** takes hours and needs an NVIDIA GPU. Times are from an RTX 4060 Laptop with 8 GB.
- **[GPU]** needs the GPU, but only for minutes.

| Step | What | Mark | Time |
|---|---|---|---|
| 1-4 | Environment, weights, tests, rehearsal | GPU for the gate, GPU tests and rehearsal | Minutes |
| 5-8 | Download and prepare the scans | CPU | About 1 hour, plus the downloads |
| 9 | Stage 1, undamaged model | **[HOURS, GPU]** | About 4 h |
| 10-11 | Stage 1 checks, timing trial | **[GPU]** | About 1 and 7 min |
| 12 | Stage 2, Block 1 | **[HOURS, GPU]** | About 11 h |
| 13 | Stage 2, Block 2 | **[HOURS, GPU]** | About 7 h |
| 14 | Stage 2, Block 3 | **[HOURS, GPU]** | About 7 h |
| 15 | Stage 2, Block 4 (extension) | **[HOURS, GPU]** | About 18 h |
| 16 | Input check for the canary analysis | CPU | Short |
| 17-18 | Canary analyses | CPU | Seconds each |
| 19-20 | Backup (optional), final figures | CPU | About 20 s for the figures |

## Read first

**Where results go.** Every script writes to `results/rerun/`. Add `--results <folder>` to use another folder, and use the same one in every step. Below, `stage1/`, `stage2/` and
`stage3/` mean the folders inside it. The original study's results are in `results/original/` and stay the results of record. Do not remove them.

**Stopping and rerunning.** An interrupted run continues where it stopped: start the same command again. Finished Stage 1 and 2 results are not made again; see [Rerunning](#rerunning).

**Stage 2 checks that the results belong together.** Before a block starts, it compares the settings, model weights, scans and internal threshold recorded for Stage 1 and for every finished
Stage 2 model with the current ones. If something differs, or was never recorded, it names it and asks `Would you like to continue? [y/N]`.
- `y` or `yes` continues. The warning goes into `stage2/log.txt`, at the start and the end of the block.
- `n` or Enter stops, and no result is changed.
- If nobody can answer, for example in a scheduled task, it stops. A block without a mismatch never asks.
- Results made before `manifest.json` existed are reported as `NOT CHECKED`. An unfinished or damaged Stage 1 stops the block without a question.

**A new run is a reproduction, not a second confirmation** (`docs/DECISIONS.md`, entry 19). With the same data, package versions and GPU the numbers should be the same. Another GPU, or a
dataset that has changed, can shift them.

## Rerunning

| Step | Already finished | Interrupted | To redo it |
|---|---|---|---|
| Stage 1 | Refuses to run | Continues from the saved batches | Remove or rename `stage1/` and `stage2/` first |
| Stage 2, each block | Refuses if all its models are finished; otherwise runs only the missing ones | Continues from the saved batches | Remove or rename that model's folder first |
| `check_stage2.py` | Runs again and replaces its two tables | Start it again | Nothing to remove |
| Stage 3 (canary) | Runs again and replaces its own earlier output | Starts over, which takes seconds | Nothing to remove |
| Figures | Draws again and replaces the old figures | Start it again | Nothing to remove |

**When a result counts as finished.** Its finish marker exists, and no file listed in its `manifest.json` is missing. The marker is written last: `internal_thresholds.json` for Stage 1, `status.json` for
each Stage 2 model. Only missing files are noticed, not edited ones. A model marked `failed` also counts as finished.

**What to remove**
- **One model:** its folder, such as `results/rerun/stage2/pruning_30/`. Only that model is made again.
- **Stage 1, or the reference model `undamaged_seed0`:** also remove all of `stage2/`, because every model there is made from them.
- **Only the scoring:** keep `stage1/cache/` or the model's `batches/` and remove the rest. That takes seconds per model instead of hours.

**Later steps do not update themselves,** and nothing warns about it. After redoing any Stage 2 model, run these again in this order: `check_stage2.py`, `run_canary.py --primary`, `run_canary.py --extension`,
`make_figures.py`.

**The original results.** New runs do not use them unless you add `--results results\original`. With that option:
- Stage 1, Stage 2 and the canary analyses refuse to run, because those results are finished. Their messages suggest removing the old results. **Never do that with the originals.**
- `check_stage2.py` and `make_figures.py` do not refuse. They replace the original endpoint tables and figures.

## Setup

### 1. Environment, then GPU check [GPU]
```powershell
uv venv .venv --python 3.11 --seed
uv pip install --python .venv\Scripts\python.exe --default-index https://pypi.org/simple --index https://download.pytorch.org/whl/cu134 --index-strategy unsafe-best-match -r requirements.lock.txt
.venv\Scripts\python.exe scripts\gpu_gate.py
```
Creates `.venv/` with the locked package versions, then checks that PyTorch computes correctly on the GPU. The check writes no files and must print `GATE PASSED`.
If security software scans web traffic, add `--native-tls` to both `uv` commands.

### 2. Model weights
First download two files by hand (links in `README.md`):
- AutoDDPM weights, saved as `weights/autoddpm_download/latest_model.pt.zip`
- SqueezeNet weights, saved as `weights/torch_home/hub/checkpoints/squeezenet1_1-b8a52dc0.pth`

```powershell
.venv\Scripts\python.exe scripts\prepare_weights.py
```
Checks both files against recorded checksums (only the AutoDDPM one stops the script if it differs; the other gives a warning), unpacks the model and converts the LPIPS weights to a safer format.
Writes `weights/autoddpm/latest_model.pt` and `weights/lpips/squeeze_v0.1.pth`.

### 3. Tests [GPU]
```powershell
.venv\Scripts\python.exe -m pytest
```
Runs all tests on made-up data. The tests of the real model are skipped if the GPU or the weights are missing.
Writes no results.

### 4. Rehearsal on made-up slices [GPU]
```powershell
.venv\Scripts\python.exe scripts\run_synthetic.py
```
Runs every planned damage level on made-up slices with a shortened schedule, in a few minutes. It shows that the code works; its numbers say nothing about real scans.
Always writes `config.yaml`, `thresholds.csv`, `slices.csv` and `lesions.csv` to `results/synthetic/`.

## Data

### 5. Healthy scans (DLBS)
```powershell
.venv\Scripts\python.exe scripts\download_dlbs.py --check
.venv\Scripts\python.exe scripts\download_dlbs.py
```
The first command lists files and sizes and downloads nothing. The second shows the OpenNeuro agreement, asks for "I agree", and downloads 3.22 GB.
Writes the scans and `participants.tsv` to `data/dlbs/`. If it stops, run it again: finished files are skipped.

### 6. Lesion scans (ATLAS R2.0)
**Download the ATLAS R2.0 dataset here:** https://fcon_1000.projects.nitrc.org/indi/retro/atlas_download.html
1. Fill in the Google form linked on that page.
2. Follow the page's Cyberduck steps to connect to the server, and download from the **R2.0** folder. The direct links on the page are for R3.0, which this project does not use.

First obtain the archive under its own terms and save it as `data/atlas_r2.0/atlas2.tar.gz` (10.63 GB in the original study; the archive may have changed since). Do not unpack it.
```powershell
.venv\Scripts\python.exe scripts\prepare_atlas.py
```
Reads the archive once (about 100 s), takes one slice per scan, scales brightness in two ways and applies the defacing rule. The original study had 655 scans, 19 excluded.
Scans that cannot be used are left out with a warning and listed in `left_out.csv`; see `docs/DATA_NEEDED.md` for what a changed dataset means.
Writes `images.npz`, `masks.npz` and `scans.csv` to `data/processed/atlas_r2.0/`.

### 7. Align the healthy scans
```powershell
.venv\Scripts\python.exe scripts\prepare_dlbs.py
```
Evens out brightness and aligns each scan to the ATLAS template, which it copies from the ATLAS archive. It took 52 minutes on the CPU, and can be stopped and restarted.
Writes `data/processed/mni_template.nii.gz`, and `cache/`, `images.npz` and `scans.csv` in `data/processed/dlbs/`.

### 8. Compare the two groups
```powershell
.venv\Scripts\python.exe scripts\compare_healthy_atlas.py
```
Compares brightness, contrast and noise between the healthy and ATLAS slices, without lesion masks or the model.
Writes `data/processed/dlbs/match_with_atlas.csv`. No later step needs this file.

## Stage 1: undamaged model

### 9. Run the undamaged model [HOURS, GPU]
```powershell
.venv\Scripts\python.exe scripts\run_stage1.py
```
Resets the internal threshold on 40 healthy scans, sets the detection thresholds on 50, measures false alarms on 100, and scores 431 lesion scans, with both brightness
scalings. About 4 hours; every batch is saved, so it can be stopped and restarted.
Writes `internal_thresholds.json`, `lesions_summary.csv`, `false_alarms.csv`, `cache/`, and the tables in `brain/` and `slice/`, all in `stage1/`.

### 10. Extra checks [GPU]
```powershell
.venv\Scripts\python.exe scripts\check_stage1.py
```
Makes the mirror check and other extra checks from the saved Stage 1 batches, in about 1 minute.
Prints its results and writes no files.

## Stage 2: damaged models

Each block starts from the internal threshold and saved batches of Stage 1. All blocks can be stopped and restarted. They wait if the GPU is too hot and warn if disk space is low.

**Every model** gets its own folder, `stage2/<model>/`, with thresholds, lesion and slice tables, summaries, healthy-scan signals, damage check, maps (`.npz`), `provenance.jsonl`,
`manifest.json` (what it was made from, and a checksum of every file) and `status.json`. Newly run models also get `batches/`.
**Every block** also writes `config_block<N>.yaml` and adds to `log.txt`, both in `stage2/`.

**After each block,** `check_stage2.py` works out the primary endpoints of all models finished so far, in under a minute on the CPU. It writes `endpoint_floor.csv` and
`endpoints.csv` in `stage2/`, replacing the earlier versions. The canary analyses need it. A backup (step 19) is optional.

### 11. Timing trial [GPU]
```powershell
.venv\Scripts\python.exe scripts\run_stage2.py --dry-run
```
Runs the 3 undamaged and 12 planned damaged models on 2 healthy scans that no other step uses, to measure time, file size and status. About 7 minutes.
Writes `timing.csv`, `log.txt` and one folder per model to `stage2_dry_run/` in the results folder.

### 12. Block 1: random variation and quantization [HOURS, GPU]
```powershell
.venv\Scripts\python.exe scripts\run_stage2.py --block 1
.venv\Scripts\python.exe scripts\check_stage2.py
```
Scores the Stage 1 run as the reference, runs the undamaged model with two more sampling seeds, then quantization at 8, 3, 6 and 4 bits. About 11 hours.
Also writes `undamaged_thresholds.json` and `noise_floor.csv` to `stage2/`.
If the undamaged runs disagree too much, it writes a warning in the log and continues. Read the results with care then.

### 13. Block 2: pruning [HOURS, GPU]
```powershell
.venv\Scripts\python.exe scripts\run_stage2.py --block 2
.venv\Scripts\python.exe scripts\check_stage2.py
```
Runs pruning at 10, 70, 30 and 50%, in that order. About 7 hours.
Writes the model folders `pruning_10`, `pruning_70`, `pruning_30` and `pruning_50`.

### 14. Block 3: weight noise [HOURS, GPU]
```powershell
.venv\Scripts\python.exe scripts\run_stage2.py --block 3
.venv\Scripts\python.exe scripts\check_stage2.py
```
Runs weight noise at 0.01, 0.3, 0.03 and 0.1 of each tensor's spread, with one random draw per level. About 7 hours.
Writes the model folders `noise_<level>_draw0`. This completes the 12 planned models.

### 15. Block 4: extension [HOURS, GPU]
```powershell
.venv\Scripts\python.exe scripts\run_stage2.py --block 4
.venv\Scripts\python.exe scripts\check_stage2.py
```
Runs the 10 extra models listed in `configs/block4.yaml`: eight levels between the planned ones and two more draws at noise 0.3. About 18 hours.
Writes 10 more model folders and `config_block4_runs.yaml`. These models are an extension, not part of the original plan.

## Stage 3: canary analyses

These analyses test whether signals measured on healthy scans warn that lesion detection has got worse. They use the CPU and read `stage2/`. They can be repeated: the random seeds are
fixed, so the same input gives the same numbers. A repeat replaces its own earlier output, never the original study's.

### 16. Check the inputs
```powershell
.venv\Scripts\python.exe scripts\run_canary.py --check
```
Checks that the files of the 12 planned models are complete and consistent. It shows no signal, loss or correlation.
Writes no files.

### 17. Primary analysis
```powershell
.venv\Scripts\python.exe scripts\run_canary.py --primary
```
The planned test on the 12 planned models. It needs Blocks 1 to 3 and `check_stage2.py`.
Writes `models.csv`, `correlations.csv`, `verdict.csv`, `within_type.csv`, `conservative.csv` and `summary.json` to `stage3/canary_primary/`.
Compare it with the original `results/original/stage3/canary_primary_correction/`, not with `canary_primary/`: the script includes the rounding fix of entry 15.

### 18. Extended analysis
```powershell
.venv\Scripts\python.exe scripts\run_canary.py --extension
```
Applies the same rule to all 22 damaged models at 20 levels. It also needs Block 4. It was pre-declared after seeing Blocks 1 to 3 and is not a second confirmation.
Writes the same files as step 17, plus `levels.csv`, to `stage3/canary_extension/`.

## Backup and final figures

### 19. Back up the results (optional)
**Everything in one zip file:**
```powershell
.venv\Scripts\python.exe scripts\zip_results.py
```
Zips the whole `results/` folder, original and rerun, to `backup/results_<date>_<time>.zip` in the repository, and checks every file in the zip. It only reads `results/` and never replaces an earlier zip.
To restore, unzip it by hand into another folder first, so that current results are not overwritten. `backup/` is on the same drive as the results, so copy important zips to another drive.
**The zip contains original scan pixels: never share it.** Do not start it while a stage is running; it stops if the results change.

**Results and code in a dated folder, without scan pixels:**
```powershell
.venv\Scripts\python.exe scripts\backup_results.py --label stage3 --folder E:\backups
```
Copies the results, code and docs to a new dated folder and checks every copy. Without `--folder` it uses `backup.folder` in `configs/default.yaml`, on drive C:.
It covers stages 1 to 3 in `results/original/` and `results/rerun/`. Of the drawn figures it copies only the files that step 20 writes, from `stage3/figures/`; any other picture in the results stops the backup. Raw scans, weights and git history are not copied.

### 20. Draw the figures
```powershell
.venv\Scripts\python.exe scripts\make_figures.py
```
Draws fifteen figures and one table from the saved results of steps 12 to 18, in about 20 seconds. It runs no model and no analysis, and can be repeated.
For the original study's figures, add `--results results\original`.
To add Figures 7 to 15 to a finished set without touching Figures 1 to 6 or the table, add `--new-only`.
Writes to `stage3/figures/`: a PNG and a CSV for each figure (`figure_1_how_it_works` to `figure_15_false_regions`), `table_all_models.csv`, and `overview.html` with everything on one page.
**Titles and captions follow the results that are drawn.** Their numbers come from the same tables as the points, and a finding is stated only if those results show it. New runs are called a reproduction.
If the results differ a lot from the original study's, some labels on the plots may overlap; the CSV files are not affected.

## Optional scripts, not needed for the figures

| Command | What it does | Writes |
|---|---|---|
| `.venv\Scripts\python.exe scripts\smoke_model.py` | [GPU] Speed, memory and repeatability on made-up slices | `results/smoke_model.png` |
| `.venv\Scripts\python.exe scripts\sample_from_noise.py` | [GPU] Images made by the model from pure noise. Needs an existing `results/` folder | `results/samples_from_noise.png` |
| `.venv\Scripts\python.exe scripts\count_healthy_fastmri.py` | Counts healthy fastMRI scans not used in training. Needs the two fastMRI+ files described in `docs/DATA_NEEDED.md` | Nothing |

**Privacy:** never share side views or any image that shows a face. See `docs/DATA_NEEDED.md`.
