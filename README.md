# Brain MRI diffusion robustness

**Authorship and tools:** The code and these documents were written with AI assistance. The study design and all approvals were made by me.

How does damaging a diffusion-based anomaly detector (AutoDDPM) change the lesions it finds?

**Status: Stages 1 to 3 are complete. To run everything yourself, follow `INSTRUCTIONS.md`.** Results are in the reports in `docs/` and in `docs/DECISIONS.md`, entries 17 and 18.

## How it works
AutoDDPM learned what healthy brain slices look like. Given a scan, it adds noise, rebuilds a "healthy" version, and
compares the two. Places that differ form an *anomaly map*. Pixels above a threshold are *flagged*. Thresholds and false
alarms count only pixels inside a fixed brain oval; counting the whole image is a secondary analysis. We damage the
model's weights, run the same scans with the same random noise, and see which decisions change.

| File | What it does |
|---|---|
| `configs/default.yaml` | Every level, seed and size |
| `src/bmdr/damage.py` | Quantization, pruning and weight noise |
| `src/bmdr/model.py` | Loads AutoDDPM, makes anomaly maps |
| `src/bmdr/thresholds.py` | Sets thresholds from healthy scans only |
| `src/bmdr/metrics.py` | Lesion detection, false alarms, decision flips |
| `src/bmdr/splits.py` | Blocks scans that were used for training |
| `src/bmdr/experiment.py` | Runs everything, saves CSV files |
| `src/bmdr/synthetic.py` | Fake slices for testing |
| `src/bmdr/atlas.py` | Loads ATLAS slices, excludes scans damaged by defacing |
| `scripts/prepare_atlas.py` | Makes the ATLAS slices from the archive |
| `scripts/download_dlbs.py` | Downloads the healthy scans (you run it) |
| `src/bmdr/align.py` | Aligns healthy scans to the ATLAS space |
| `scripts/prepare_dlbs.py` | Makes the healthy slices (about 1 hour) |
| `scripts/compare_healthy_atlas.py` | Compares healthy and ATLAS slices |
| `src/bmdr/stage1.py` | Stage 1 summaries: detection by size, intervals, chance check |
| `scripts/run_stage1.py` | Runs the undamaged model on the real scans (about 4 hours) |
| `scripts/check_stage1.py` | Extra checks on the Stage 1 results |
| `src/bmdr/stage2.py` | Stage 2 order, scoring, noise floor, healthy-scan signals, safety pauses |
| `scripts/run_stage2.py` | Runs one Stage 2 block, or the two-scan timing trial |
| `src/bmdr/record.py` | A record beside each finished result, so results are not lost or mixed |
| `scripts/check_stage2.py` | Works out the endpoints from the Stage 2 tables |
| `scripts/run_canary.py` | The canary analyses (Stage 3) |
| `scripts/make_figures.py` | Draws the figures |
| `scripts/backup_results.py` | Checked backup to another folder (optional) |

## Set up (Windows, NVIDIA GPU)
```powershell
uv venv .venv --python 3.11 --seed
uv pip install --python .venv\Scripts\python.exe --default-index https://pypi.org/simple --index https://download.pytorch.org/whl/cu134 --index-strategy unsafe-best-match -r requirements.lock.txt
.venv\Scripts\python.exe scripts\gpu_gate.py
```
If security software scans web traffic (Norton does), add `--native-tls` to the `uv` commands.

Weights (never commit these):
- AutoDDPM: [link in the authors' README](https://github.com/ci-ber/autoDDPM), saved as `weights/autoddpm_download/latest_model.pt.zip`
- SqueezeNet: https://download.pytorch.org/models/squeezenet1_1-b8a52dc0.pth, saved in `weights/torch_home/hub/checkpoints/`

Then run `.venv\Scripts\python.exe scripts\prepare_weights.py`, which checks and unpacks them.

## Run
```powershell
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe scripts\run_synthetic.py
```

See `docs/STAGE0_REPORT.md` and `docs/STAGE1_REPORT.md` for findings and open decisions, `docs/DECISIONS.md` for choices fixed
before results, and `docs/DATA_NEEDED.md` for the data list.

**Privacy:** never put side views or any image showing a face into a report, figure or anything shared.

## License
`third_party/autoDDPM` is GPL-3.0 (see its `LICENSE` and `CHANGES.md`). Sharing this project, which builds on it, means
following GPL-3.0. Data and weights are never part of this repository.
