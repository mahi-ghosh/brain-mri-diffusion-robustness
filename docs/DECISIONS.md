# Decision log

Decisions and when they were made. Each entry says which results were known at the time.

## 1. Brightness is scaled by the brain area, for ATLAS and healthy scans alike
**Recorded 23 December 2026, 15:23 EST.** Approved the same day. At this point the model had not been run
on any real MRI scan, so no lesion result existed.

**What was decided**
1. Main analysis: each slice is divided by its 98th percentile *inside a fixed oval over the brain*, then cut off at 0 and 1.
   The oval and the percentile are the same for every scan and both groups (`configs/default.yaml`).
2. ATLAS gets no N4 brightness-evening step. The healthy scans keep theirs.
3. In Stage 1 the undamaged model is run with **both** scalings (brain area, and the paper's whole slice), and both are reported.
   Each scaling uses thresholds set on healthy scans prepared the same way.
4. Brain-area scaling stays the main analysis whichever scaling finds more lesions. Any later change must be a new entry here
   saying it was made after seeing results.

**Reasons.** Measured on 636 ATLAS slices and 336 healthy slices (aged 50+), from images only, without lesion masks or the model.
"Separation" is 0.5 when the two groups cannot be told apart, and 0 or 1 when they are completely different.

| Typical (median) value | Whole slice: ATLAS / healthy / separation | Brain area: ATLAS / healthy / separation |
|---|---|---|
| Brain brightness | 0.586 / 0.863 / 0.932 | 0.811 / 0.845 / 0.660 |
| Brain contrast | 0.453 / 0.617 / 0.688 | 0.642 / 0.607 / 0.375 |
| Fine detail in brain | 0.035 / 0.048 / 0.810 | 0.048 / 0.047 / 0.445 |
| Scalp and skull brightness | 0.639 / 0.714 / 0.710 | 0.819 / 0.701 / 0.185 |
| Background noise | 0.014 / 0.001 / 0.009 | 0.020 / 0.001 / 0.005 |

- Thresholds are set on healthy scans and used on ATLAS, so the brains should look alike. Brain-area scaling makes them much closer.
- With whole-slice scaling, bright scalp sets the scale in many ATLAS scans and leaves the brain dark.
- N4 on a random 48 ATLAS scans changed brain brightness only from 0.828 to 0.835 (brain-area scaling), so it was not worth adding.

**Known costs**
- It departs from the AutoDDPM paper, so our main numbers are not directly comparable with theirs.
- Scalp brightness matches slightly *worse*: ATLAS scalp becomes brighter than healthy scalp (it was darker with whole-slice scaling).
- ATLAS keeps more background noise than the healthy scans with either scaling.
- The model may react differently to brighter ATLAS images. This is unknown until Stage 1.

## Open, to settle before Stage 1 (settled by entry 2)
The code counts every pixel brighter than 0.05 as "brain" when it sets thresholds and counts false alarms
(`thresholds.foreground_intensity`). These scans have a skull, so that includes scalp and skull: in a
typical slice, 50% of the counted pixels in ATLAS and 41% in healthy scans lie outside the brain oval (brain-area scaling).
Not decided yet.

## Files made under entry 1
SHA-256 of `images.npz`: ATLAS `63a192b9c862e5f171b10667a3789e8275678a13fd352845c319cd37689e83b2`,
healthy `9ce3b85784edbbd5cce2bcfceb65368ad5bd34a17642e41ca4ba1161d90542c5`.

## 2. Thresholds and false alarms count only pixels inside the brain oval
**Recorded 23 December 2026, 15:39 EST**, before the code was changed. Approved the same day. The model had still
not been run on any real MRI scan, so no lesion or false-alarm result existed.

**What was decided**
1. Main analysis: thresholds are set from, and false alarms counted in, the pixels inside the fixed brain oval of entry 1.
   Every pixel inside the oval counts, whatever its brightness, so the counted area is the same for every scan and both scalings.
2. Lesions are still scored in full, including any part that extends past the oval.
3. Secondary analysis, also reported: whole-image counting, meaning every pixel brighter than 0.05 anywhere in the slice
   (the earlier rule). It gets its own thresholds, set and applied with that same rule.
4. The same rule applies to resetting AutoDDPM's internal 0.13 threshold on healthy scans, if that is done in Stage 1.
5. The oval analysis stays the main one whichever finds more lesions. Any change must be a new entry here.

**Reasons**
- These scans include the skull. Under the earlier rule, in a typical slice 50% of counted pixels in ATLAS and 41% in healthy
  scans were outside the oval, mostly scalp and skull.
- Scalp brightness differs between the two groups (entry 1), so scalp could shift the thresholds and add false alarms that
  have nothing to do with the brain.
- The oval was fixed earlier from images only, for the defacing rule. No lesion mask is involved.

**Known costs**
- An oval is only an approximate brain outline: a little skull may be counted and a little brain missed.
- False alarms outside the oval do not appear in the main analysis. The secondary analysis shows them.
- A lesion part outside the oval is judged with a threshold that was set inside it.

## 3. Stage 1 analysis plan
**Recorded 23 December 2026, 15:47 EST**, before the model was run on any real scan. The 40/50/59+ split, both
scalings and both ways of counting were approved earlier.

1. **Healthy scans** (DLBS, aged 50+, 336 people), split at random with a fixed seed: 40 to reset the internal threshold, 50 to set
   detection thresholds, 100 to measure false alarms. The other 146 are not used in Stage 1.
2. **Lesion scans:** the ATLAS scans that pass the defacing rule and show a lesion on the 128x128 slice (431).
3. **Internal threshold (published value 0.13).** The authors' README says to reset it for each dataset so that at most 5% of healthy
   pixels exceed it. We do this on the 40 scans, inside the brain oval, once per brightness scaling, with the undamaged model.
4. **Main result:** brain-area scaling, oval counting, and the threshold that flags at most 1% of healthy pixels. The other
   combinations and the slice-level rule (at most 10% of healthy slices with any flag) are reported beside it.
5. **Chance check.** Each lesion is also scored on the anomaly map of a different ATLAS patient. A detector that really sees
   lesions must do clearly better than this.
6. **What counts as "too few lesions".** Judged on the main result only: fewer than 20% of lesions detected, or the 95%
   interval for (detected minus chance check) includes 0. The same test is shown for each size group. If it is met, work stops there.
7. 95% intervals come from resampling whole patients, because lesions in one patient are not independent.

## 4. Stage 2 merged plan (APPROVED, see entry 5)
**Written 24 December 2026, 01:48 EST**, after the Stage 1 results and before any damaged model was run on a real scan.
**Status: approved on 24 December 2026 (entry 5).** No real Stage 2 run starts before
Block 1 is separately approved to start. The rules have not changed since the tagged version (`prereg-stage2`); some wording has.
Changed on 24 December 2026, before approval and before any real run: first part B (checkpoints), then at 02:05 EST
parts B, C, F and H (canary target, collapsed rule, permutation test, identical-runs pause, extra noise draws, backup).
It merges the original brief, entries 1-3 and the Stage 2 notes.

### A. What stays as in Stage 1
Noise levels t = 200 and 50, 5 resampling steps, batches of 8, the same slices, brain-area scaling, the same 50 calibration scans,
100 reserved healthy scans and 431 ATLAS scans. The internal threshold stays at the Stage 1 value (0.106) for every model and under
both policies; only the final threshold is ever recalibrated ("Stage 1 settings stay unchanged").
Lesion masks only score. Damage applies to the U-Net's weight matrices and kernels, not to biases or normalisation layers.

### B. Blocks and checkpoints
| Block | Runs, in this order | Checkpoint |
|---|---|---|
| 1 | **2a:** undamaged, sampling seeds 1 and 2 (seed 0 is the Stage 1 run). Automatic noise-floor check (C2). **2b:** quantization 8, 3, 6, 4 bits | One, after 2b: noise floor, and the quantization damage curve against it |
| 2 | **2c:** pruning 10, 70, 30, 50% | One, after 2c |
| 3 | **2d:** weight noise 0.01, 0.3, 0.03, 0.1 of each tensor's std | One, after 2d |

- There is no stop between 2a and 2b, unless the three undamaged runs disagree substantially (C2). Then the run pauses and reports.

- Damaged models all use sampling seed 0, so they see the same random noise as the undamaged reference.
- Weight noise is **one random draw per level**, and all four levels use the same draw at different sizes. Results for
  a level therefore describe that one draw. **Extra draws are deferred until after block 3**, and then need approval. The
  config already allows them (`seeds.damage`).
- At each checkpoint: a plain-English report, a commit of code and docs only, a backup of the results folder to an external
  drive (the path is given, and permission asked, before anything is written there), then wait for approval.
- Signals, analyses and damage levels do not change after interim numbers are seen.

### C. Rules fixed now
1. **Noise floor.** For each pair of the three undamaged runs: the difference in lesions found and the share of lesions whose
   found/missed decision flips. The floor is the largest value among the three pairs.
2. **"Disagree substantially".** On the main result, under either policy: any pair differs by more than 5 percentage points in
   lesions found, or more than 15% of lesions flip. If so, the run pauses before 2b and reports.
   **It also pauses if the runs are exactly identical**, because the sampling seed is then probably not being applied. The check compares the
   saved anomaly maps of the 100 healthy and 431 ATLAS scans, pixel by pixel, and pauses if even two of the three runs match completely (two
   rather than all three). Otherwise 2b starts by itself.
3. **Failed model.** Any output that is not a finite number: recorded as failed, not scored, levels unchanged.
4. **Collapsed model (the measure and the 0.2 limit were set before the timing trial; using only the 100 healthy scans was fixed after it).** For each of the 100 reserved healthy scans, take the
   Pearson correlation, over the pixels inside the brain oval, between the input image and the model's first rebuilt image (before any
   repainting). A completely flat rebuilt image counts as 0. The model is **collapsed if the median of these 100 correlations is below 0.2**.
   The same scans, formula and limit apply to every model, undamaged ones included. No lesion scan, mask or threshold is involved.
   Collapsed models are labelled and **scored exactly like the others**. The same number is saved for the other scan groups, for information only.

### D. Damage check before each model runs
Pruning: share of weights that are zero. Quantization: rounding error relative to each tensor's std, and the number of distinct values
per channel. Weight noise: measured noise divided by each tensor's std. Damaged weights are never saved.

### E. Outputs for every model
- Both policies: (a) the undamaged seed-0 threshold, (b) the threshold reset on that model's 50 calibration scans.
- Main result: oval counting, 1% of healthy pixels. Whole-image counting is secondary. The "10% of slices" rule is also saved, but no
  conclusions are drawn from it, because Stage 1 showed a floor effect there.
- Lesions found at 10% overlap (main) and 50%, by size, with patient-level 95% intervals, the chance check, the mirror check and flips.
- False alarms on the 100 reserved scans, and the maps and flags needed for a detection-versus-false-alarm curve. The curve is only
  descriptive and never picks a threshold.
- Per-scan and per-lesion files stay in `results/`, ignored by git.

### F. Canary study (data collected now, analysed once in Stage 3)
A canary is a number measured on healthy scans that might warn that lesion detection has got worse.

**Saved for each of the 100 scans, inside the oval:** reconstruction error; anomaly-score quantiles 50, 90, 99, 99.9; maximum; share
flagged at the undamaged threshold; internal-mask area; and the difference of each from the undamaged seed-0 model on the same scan.

**Candidate signals (five):**
| Signal | Plain meaning |
|---|---|
| S1 reconstruction error | Mean absolute difference between the scan and the model's first rebuild |
| S2 99th percentile score | How odd the oddest 1% of the brain looks |
| S3 99.9th percentile score | The same for the oddest 0.1% |
| S4 share flagged | Share of the oval above the undamaged model's threshold (policy a) |
| S5 internal-mask area | Share of the oval the model chose to repaint |

Saved but not candidates: the 50% quantile, which was exactly 0 for all 100 scans in the Stage 1 undamaged run; the maximum, which
depends on a single pixel; and the 90% quantile, which was 0 for 8 of the 100 scans, sits close to S2 and S5, and would add one more test.
The list was fixed at these five; the 90% quantile is not added.
Anything relying on a threshold reset under policy (b) is not allowed.

**What the signals are tested against**
- **Primary target:** signed loss under policy (b) = share of lesions found by the undamaged model minus the share found by the damaged
  model, each at its own recalibrated threshold. Positive means damage lost lesions; negative means it found more. Overall and by size.
- **Secondary target:** absolute change under policy (a) = the size, sign ignored, of the same difference at the undamaged threshold.
  Always shown beside the share of healthy pixels flagged on the 100 reserved scans, with the direction of the change, because a
  model that flags more can find more lesions without being better.
- Both use the main result: oval counting, 1% pixel rule, 10% overlap.

**Test**
1. Signal value for a model: the size (sign ignored) of its average paired change over the 100 scans.
2. Spearman rank correlation between each signal and each target across the 12 damaged models, overall and by size. Ties share their
   average rank. The extra undamaged runs are not included.
3. 95% intervals: 2,000 resamples of whole patients. Each redraws the 100 healthy people and the 431 ATLAS patients separately, uses the same
   redrawn people for every model, and recomputes every signal, target and correlation. Thresholds stay as they were set.
4. **Permutation test: what is shuffled.** Each damaged model has five signal values and one loss value. The test shuffles **which
   loss value belongs to which model**. The five signal values of a model stay together and stay in place. All 12 loss values are shuffled
   freely across the three damage types. Patients, scans, lesions and pixels are never shuffled, and no loss is recomputed.
   100,000 shuffles with a fixed seed, the same ones for every signal. One-sided p = (1 + shuffles whose correlation is at least the
   real one) / (1 + 100,000).

**Success rule.** Judged only on the primary target, all lesions together. Sizes and the secondary target are reported without a
success verdict. A signal succeeds only if all hold:
- the correlation is at least 0.7 and its 95% interval lies above 0;
- the permutation p is below 0.05 after Holm correction for 5 tests (one per signal; it was 10 before the primary target was fixed);
- the correlation is positive within at least two of the three damage types.

A signal that is the same for every model has no correlation and does not succeed. If the largest primary loss does not exceed the policy (b)
noise floor for lesions found, or fewer than 8 models can be scored, the result is "cannot be tested", not a failure. All five signals are
reported whatever happens.

**Sensitivity analysis: collapsed models.** The whole canary analysis is run twice: with every scored model (this gives the verdict), and
again without the collapsed ones (C4). Both are reported side by side. If a verdict differs, the report says the finding depends on
collapsed models. If fewer than 8 models remain, the second analysis reports correlations without a verdict. If none collapsed, it
says so.

**Limits.** This can only catch damage that shows up on healthy scans. Damage that hides lesions and leaves healthy scans unchanged is
invisible to it. There are only 12 models, resampling patients does not cover the choice of models, and signals that all grow with
damage strength will correlate with each other.

### G. Running safely
Finished batches are kept, so any part can restart. Progress, GPU temperature and free disk space are logged. The run pauses if free
space is under 20 GB, or if the GPU stays above 85 C for 3 minutes, and continues once space is free or the GPU is at 75 C or less.
No per-step diffusion images are saved. The timing trial uses 2 healthy scans from the 146 that are otherwise unused, and only its
time, file size and failed/collapsed status are looked at.

### H. Differences between the sources, and which one this plan follows
| Topic | Original brief | Entries 1-3 | Stage 2 notes | Plan |
|---|---|---|---|---|
| Healthy scans | fastMRI and IXI | DLBS, aged 50+ | "100 reserved scans" | DLBS |
| ATLAS release | "To be confirmed"; paper used v2.0 | R2.0, 431 usable scans | Defers to this file | R2.0 |
| Stops | End of each stage | - | First: after 2a, 2b, 2c, 2d. Corrected: after 2a + 2b, 2c, 2d | Corrected notes |
| Order of levels | None | - | Mildest and harshest first | Notes |
| Sampling seeds | "Fixed seeds" | One seed used | Two extra undamaged runs | Notes |
| Overlap to count as found | 10% | 10% | 10% and 50% | Both; 10% stays main |
| Chance and mirror checks | None | Chance planned; mirror added after Stage 1 results | Both, every model | Both, planned from now on |
| Threshold rules | Pixel and slice rule | Pixel rule is main | Only "both policies" | Both saved; slice rule descriptive |
| Counting area | Not stated | Oval main, whole image secondary | Oval for canary signals | Entry 2 |
| Brightness scaling | Not stated | Brain main; whole slice in Stage 1 only | Not mentioned | Brain only |
| Internal threshold | Not mentioned | Reset once on 40 scans | "Settings unchanged" | Fixed at 0.106 |
| Raw results | Save raw CSVs | - | Only aggregate CSVs and top-down figures in the repo | Raw files in ignored `results/` |
| Canary study | None | None | New; target and sensitivity analysis fixed in later notes | Part F |
| Approval | Required | Required | Signals need approval; later notes mark the whole plan as pending approval | Nothing runs until confirmed |
| Damage check, safety limits, backup | None | - | New | Parts B, D, G |

**Points that were unclear, now settled**
1. "Commit code and docs only" and "keep aggregate CSVs and figures in the repo" could conflict. For now they stay in the
   ignored `results/` folder and are not committed.
2. Backups go to an external drive, at a path to be given. Nothing is written there without asking first.
3. "Before running anything" and "two-scan dry run first" are read as: the small timing trial before approval, every real run after it.

### I. Timing trial, 24 December 2026, 01:52-01:59 EST (approved with the rest)
All 15 models (3 undamaged, 12 damaged) ran on 2 healthy scans from the 146 that no other step uses. The code stops if these scans overlap
the 40, 50 or 100. They set no threshold and enter no signal or result. Only the facts below were looked at.

- **Time:** 20-26 s for 2 scans, 11.4 s per scan on average, damaged or not. Stage 1 took 11.3 s per scan over 581 scans.
- **Estimate:** 1.8 h per model. Block 1: 11 h (6 runs). Blocks 2 and 3: 7.3 h each (4 runs). **Total about 26 h, up to 30 h** at the
  slowest pace seen. Scoring adds about 10 s per model.
- **Storage:** about 135 MB per model, so **about 2 GB** for the 14 new runs, and the same again for each full backup. 857 GB is free.
- **GPU:** 58-71 C.
- **Status:** 14 models gave normal output. **Pruning 70% met the "collapsed" rule** (C4) on these 2 scans. The level stays. If the
  real run agrees, it is recorded as collapsed and still scored.

| Damage check | Mild to harsh |
|---|---|
| Pruning 10, 30, 50, 70%: share of targeted weights that are zero | 10.0%, 30.0%, 50.0%, 70.0% |
| Quantization 8, 6, 4, 3 bits: rounding error / tensor std (median over tensors) | 0.007, 0.031, 0.136, 0.319 |
| Weight noise 0.01, 0.03, 0.1, 0.3: measured noise / tensor std (median) | 0.010, 0.030, 0.100, 0.300 |

18,467,072 of the U-Net's weights are targeted, 99.8% of them.

## 5. Approval, primary endpoints of Stage 2, saved outputs and backup
**Recorded 24 December 2026, 02:13 EST**, before any real Stage 2 run. Only the two-scan timing trial has used damaged weights.

### Approval
**Entry 4 was approved as written** on 24 December 2026, including the narrowed success rule (primary
target only, 5 tests). The approval covers entry 4 as tagged `prereg-stage2`. The endpoints below were added afterwards.

**This entry (endpoints E1 to E3) was also approved as written** on 24 December 2026. That covers the
version in commit `afbc263`. The noise-floor definition below was added afterwards, at 02:16 EST, before any real run.

### Primary endpoints: how much does each kind and level of damage change detection?
All use the main result of entry 3 (brain scaling, oval counting, 1% pixel rule, 10% overlap), for each of the 12 damaged models, always
against the undamaged seed-0 model on the same patients.

| Endpoint | Definition | Compared with |
|---|---|---|
| E1 Change in lesions found | Share found damaged minus share found undamaged, overall and by size, under each policy | Noise floor: the largest difference between any two undamaged runs, same policy and size |
| E2 Change in healthy false alarms | Policy (a): share of healthy oval pixels flagged on the 100 reserved scans, damaged minus undamaged | The same difference between undamaged runs |
| E3 Decision flips | Share of lesions that go from found to missed, and from missed to found, given separately, under each policy | The same shares between undamaged runs, in either direction |

1. Every endpoint is given with a 95% interval from 2,000 resamples of whole patients.
2. A change is called **"beyond the noise floor"** only if its 95% interval excludes 0 and its size exceeds the noise floor (E1, E2).
   For E3 the share of flips must exceed the noise floor, and its interval is shown.
3. Under policy (a), E1 is always read together with E2, because a model that flags more can find more lesions without being better.
4. All 12 models are reported, collapsed ones included and labelled. Failed models are listed as failed.
5. These are estimates, not a hunt for the best p-value: no p-values are given, and there is no correction for looking at 12 models. The
   report says so.
6. Secondary: 50% overlap, whole-image counting, the slice rule (no conclusions), false alarms under policy (b), chance and mirror checks,
   lesions no longer reachable, and results plotted against the common damage size.
7. The sign here is damaged minus undamaged. The canary target in entry 4 is the same number with the opposite sign.

### Exactly how the noise floor is computed
**The three runs** are the same undamaged model with sampling seeds 0, 1 and 2, on the same scans. Only the random noise differs. That gives three
pairs: 0-1, 0-2 and 1-2. Everything uses the main result (oval counting, 1% pixel rule, 10% overlap) and the same internal threshold (0.106).

**Thresholds.** Under policy (a), all three runs use the seed-0 threshold. Under policy (b), each run uses the threshold set from its own maps of the 50
calibration scans.

| Endpoint | For each pair of runs | Noise floor |
|---|---|---|
| E1 | Share of lesions found in one run minus the share found in the other, sign ignored | Largest of the 3 values, separately for each policy and for all, small, medium and large lesions |
| E2 | Share of healthy oval pixels flagged under policy (a), all 100 scans pooled, one run minus the other, sign ignored | Largest of the 3 values |
| E3 | Share of all lesions in the group found in the first run but missed in the second, and the share the other way round | Largest of the 6 values (3 pairs x 2 directions), separately for each policy and size |

- Lost lesions and gained lesions are each compared with that one E3 value.
- The floor is a single number from the observed shares, without an interval. It is computed once, after 2a, and then used unchanged for every
  damaged model in all three blocks.
- The automatic pause before 2b (entry 4, C2) uses all lesions together: the E1 value (limit 5 percentage points) and the **total** flip share of a
  pair, lost plus gained (limit 15%), under both policies.

**Limits.** Three undamaged runs give only three pairs, so the noise floor is rough. Damaged models share the reference's sampling seed, so their
changes contain less random variation than the noise floor does.

### Saved for every model
Saving only; no setting or design changed. "Added" items were missing until now.
- One row per lesion and threshold: patient, site, size, overlap as a number, found at 10% and 50%, reachable share, chance and mirror results.
- Thresholds for both policies; **added:** how many healthy scans set each one, and on which model.
- Damage check in each type's own unit; **added:** one common damage size, |change in weights| / |original weights| over all targeted
  weights (0 = untouched, 1 = all set to zero).
- Full 128x128 anomaly maps and flags, not cut to the oval; **added:** the internal mask beside the ATLAS maps.
- **Added:** model, damage type and level, seeds, config fingerprint and commit in every table and array file, and one line per start with the full
  config in `provenance.jsonl`. The raw batch files in `batches/` rely on that file, in the folder above them.

### Backup (replaces the external drive in entry 4, part B)
At each checkpoint `scripts/backup_results.py` makes a new dated folder in `C:/repos/brain-mri-diffusion-robustness-backup`, holding the Stage 2
results, the code, config and docs, and a git bundle. Every copy is checked by SHA-256. Earlier backups are never changed. No backup is made if it
would leave less than 20 GB free on C:. Raw scans, weights and the face-visible folder are refused. C: and D: are separate physical drives.

## 6. Approval of Block 2, files changed since Block 1, and a wider backup
**Recorded 24 December 2026**, after the Block 1 report and before Block 2.

**Approval.** Block 2 was approved: pruning at 10, 70, 30 and 50%, in that order, with no change to design, settings or run code.
The canary analysis stays reserved until Block 3 is done. The idea that damaged models hide lesions by rebuilding the brain too dark stays **exploratory**: it
was noticed after seeing Block 1's results and was not tested directly.

**Files changed between `48f4489` (used by Block 1) and `53a1ceb` (Block 1 checkpoint).** All four are new files; no existing file was edited.

| File | What it is | Loaded by the run? |
|---|---|---|
| `docs/STAGE2_BLOCK1_REPORT.md` | Report | No |
| `scripts/check_stage2.py` | Works out endpoints from saved results | No |
| `src/bmdr/endpoints.py` | The endpoint calculation it uses | No |
| `tests/test_endpoints.py` | Tests for it | No |

**None is run code.** This was checked by loading `scripts/run_stage2.py` with the model and listing every project file Python loaded. The commit holding
this entry also changes only `docs/DECISIONS.md`, `scripts/backup_results.py` and `tests/test_backup.py`, which the run does not load either.
The config file is unchanged (fingerprint `ad438e6c870a0e05`), so Blocks 1 and 2 use the same run code and settings.

**Wider backup (requested).** Backups now also hold `results/stage1/`, which contains the seed-0 baseline that every damaged model is
compared with. Only tables, logs, settings and arrays are accepted; any picture in the results folders stops the backup.

**Scan pixels are left out (to follow the "no raw scans" rule).** Each batch file holds two arrays, `stitch` and `x_rec`, in which only the masked part
is repainted. In the four batches checked, 86-95% of their brain pixels were the original (prepared, 128x128) scan pixels. The backup now leaves both out,
lists the files concerned in `SCAN_PIXELS_LEFT_OUT.txt`, and compares every other array with the original value by value. No analysis uses either array.
The first rebuild (`x_rec_orig`) is kept: it is made by the model, although it resembles the patient's scan.
The Block 1 backup of 24 December, 13:09, was made before this was noticed and **does contain** these two arrays for its Stage 2 batches.

## 7. Approval of Block 3, a plan for possible extra levels, and a second canary sensitivity analysis
**Recorded 24 December 2026, 22:30 EST**, after the Block 1 and 2 results were seen (8 of the 12 damaged models), before Block 3,
and before any canary analysis.

**Approval.** Block 3 is approved: weight noise at 0.01, 0.3, 0.03 and 0.1 of each tensor's std, in that order, one draw per level, with no change to
design, settings or run code. The canary analysis stays on hold until Block 3 is done.

### Extension plan: extra damage levels, if any are added later
1. Extra levels may only be **midpoints between neighbouring existing levels**. They are not chosen using lesion results.
2. The possible midpoints are listed now:

| Damage | Existing levels | Possible extra levels |
|---|---|---|
| Quantization, bits | 8, 6, 4, 3 | 7, 5 (nothing whole lies between 4 and 3) |
| Pruning, % | 10, 30, 50, 70 | 20, 40, 60 |
| Weight noise, share of std | 0.01, 0.03, 0.1, 0.3 | 0.017, 0.055, 0.17 (midpoints on a ratio scale, because these levels grow about threefold each step) |

3. **The analysis of the 12 original models stays the primary canary test** and gives the only verdict. Any larger set is reported separately, labelled "extension",
   and cannot change that verdict.
4. Extra models use the same scans, settings, sampling seed, thresholds, noise floor and scoring. Every extra model that is run is reported.
5. Nothing extra runs without approval.

**Limit, stated openly.** The midpoint rule uses no results, but it was written after Blocks 1 and 2 were seen. The two examples given with it, 5 bits and 20%
pruning, lie where those blocks showed the steepest loss. If only some of the listed midpoints are run, the report must say which, and why.

### Second canary sensitivity analysis (exploratory)
**Reason.** The collapsed rule labelled only 70% pruning, although 50% pruning also finds no lesions after recalibration. **The collapsed rule is unchanged**, and so is
the planned analysis with and without collapsed models (entry 4, F).

**What is added.** The canary analysis is also run without any model whose recalibrated detection is not above chance.
- **"Not above chance" means:** under policy (b), main result, all lesions together, the lower end of the 95% interval of (share found minus share found by
  chance, i.e. on other patients' maps) is 0 or less. This is the `minus_chance_low` value already saved for every model.
- **Under this rule, 3 of the 8 models so far would be left out:** 3 bits (-15.0), 50% pruning (-3.2) and 70% pruning (-3.4). 4 bits (+5.9) and 30% pruning (+4.5)
  stay in. Block 3 models are judged by the same rule.
- It reports correlations and intervals **without a success verdict**, however many models remain.

**It is clearly exploratory, for two reasons.** It was added after seeing results, and it removes models because of how well they find lesions, which is the
very thing the canary signals are tested against. That can raise or lower a correlation by itself. The verdict comes only from the primary analysis of entry 4.

## 8. Approval of Block 4 (extension), and the exact canary code
**Recorded 25 December 2026, 12:52 EST**, after all 12 planned models were run and reported, before Block 4 and before any canary
correlation was calculated.

### Block 4: extra models, all labelled "extension"
The Block 3 checkpoint is accepted. **All eight** midpoints of entry 7 and **two more random draws at noise 0.3** were approved, before any canary
result was seen. The list is in `configs/block4.yaml`. Order (the two draws first, because one draw per level was the main limit of Block 3):

| Order | Model | Damage draw | Why |
|---|---|---|---|
| 1, 2 | Noise 0.3 | 1, 2 | How much one random draw matters |
| 3 | Quantization 5 bits | - | Between 6 and 4 |
| 4 | Pruning 20% | - | Between 10 and 30 |
| 5 | Noise 0.17 | 0 | Between 0.1 and 0.3 |
| 6 | Pruning 40% | - | Between 30 and 50 |
| 7 | Quantization 7 bits | - | Between 8 and 6 |
| 8 | Noise 0.055 | 0 | Between 0.03 and 0.1 |
| 9 | Pruning 60% | - | Between 50 and 70 |
| 10 | Noise 0.017 | 0 | Between 0.01 and 0.03 |

- Expected time: 1 h 45 to 1 h 54 per model, about 18 h in total.
- The new noise levels use the same random draw (0) as the original four, at a new size. All models use sampling seed 0.
- **Run code changed since Block 3 (`91da845`):** `scripts/run_stage2.py` accepts `--block 4`, and `src/bmdr/stage2.py` reads the list. Damage, model, scoring and
  threshold code did not change. `configs/default.yaml` did not change, so the settings fingerprint is still `ad438e6c870a0e05`.
- `scripts/backup_results.py` now also copies `results/stage3/` and accepts the label `block4`.

### The canary code
`src/bmdr/canary.py` and `scripts/run_canary.py` follow entry 4 (F) and entry 7. The primary analysis names its 12 models from the config, so a Block 4 model
cannot enter it. Each analysis stops if its results already exist, so it runs once. It uses the CPU only. Details that entry 4 left open:
1. The two sensitivity versions (without collapsed models; without models not above chance) are calculated in the same single run as the primary analysis.
2. P-values are calculated only for the primary target with all lesions together. Sizes and the secondary target get correlations and intervals.
3. A signal that is equal for all models gets p = 1. A resample in which a correlation does not exist is left out of the interval, and counted.
4. "Largest loss exceeds the noise floor" uses the policy (b) floor of entry 5 for all lesions (1.43 points).
5. "Positive within a damage type" means a rank correlation above 0 among that type's models.
6. **Extension (replaced by entry 9 before anything was run):** all planned and extra models together, each counted as one model, in the same three versions: correlations and intervals only, no
   p-values and no verdict. Noise 0.3 then counts three times, and models at neighbouring levels are not independent.

**Stated openly.** This code was written after the losses of all 12 models were known. The checking scripts at Blocks 1 to 3 also printed each model's average signal
changes, so they had been seen when the code was written. No correlation, interval or p-value was calculated. The signals, targets and success rule are those fixed
in entry 4, before any damaged model ran. The code was tested on made-up numbers only; on the real files, only completeness and consistency were checked.

## 9. Extended canary analysis: 12 planned plus 10 Block 4 models
**Recorded 25 December 2026, 14:18 EST**, before Block 4 was launched, so before any Block 4 result exists, and before any canary
correlation was calculated.
**Text clarified 28 December 2026, 18:35 EST**, after Block 4 results were known and before any canary analysis. The additions are dated
below, and two more points were spelled out. They describe what the code already did when this entry was written; no code or rule changed.

### What it is, and what it is not
- **The 12-model analysis of entry 4 stays the primary, pre-registered result.** Its models, rules and verdict do not change, whatever the extended analysis shows.
- **Label, used wherever it is reported: "pre-declared after seeing Blocks 1 to 3, not a second confirmation".** Its rules are fixed before Block 4, but after the
  losses and average signal changes of the 12 planned models were seen. It also contains those 12 models, so it is not independent of the primary analysis.
- It replaces point 6 of entry 8 and, for the extended set only, the "no verdict" part of entry 7. It now gets p-values and a statement of whether each signal meets
  the rule. That statement is about the extended set only. The extended version that leaves out models not above chance still has no p-values and no verdict
  (added 28 December 2026).

### Same as the primary
The same five signals; the same primary target (loss under policy (b), all lesions) and secondary target; 2,000 resamples of people; 100,000 shuffles, one-sided;
Holm correction over the five signals; the same seed and noise floor. **Same success rule:** correlation at least 0.7, interval above 0, Holm-corrected p below 0.05,
and a positive correlation within at least two of the three damage types. "Cannot be tested" if the largest loss is within the noise floor or fewer than 8 levels
remain (levels are counted, not models). Same three versions: all models; without collapsed models; without models not above chance (exploratory, no p-values and no verdict).
"Positive within a damage type" (entry 8, point 5) is judged on that type's **levels**, not its models: 6 for quantization, 7 for pruning, 7 for noise, with the three
noise 0.3 draws as one averaged level (added 28 December 2026; the code has done this since `ca9cbbd`, before Block 4). In the primary analysis every level is one model.

### The three noise 0.3 draws count as one level
1. Each draw's signals and losses are worked out separately, exactly as for any other model. **Their plain averages then form one point**, so noise 0.3 does not count
   three times.
2. The size of each draw's signal is taken before averaging, so draws that move in opposite directions do not cancel out.
   **Secondary target (added 28 December 2026):** the same order. Each draw's change under policy (a) loses its sign first, then the three sizes are averaged, also
   inside each resample. The primary target keeps its sign, so there the signed losses are averaged.
3. The 22 models therefore give **20 points**: 6 for quantization, 7 for pruning, 7 for noise. All other levels have one model.
4. For the intervals, all models use the same redrawn people, and the draws are averaged inside each resample. The intervals therefore cover the choice of people,
   not the luck of the random draw.
5. A failed draw is left out, and so is a draw excluded by one of the sensitivity versions. The level is the average of the draws that remain. This is reported.
6. The three draws are also reported separately, to show how much one random draw matters.

### How the permutation test treats the extended set
The 20 levels are shuffled, not the 22 models: each shuffle deals the 20 losses out again at random over the 20 levels, across all damage types, as in the primary
analysis. The averaged noise 0.3 level moves as one unit.

**Limit, stated openly.** This test treats levels as interchangeable. They are not fully so: neighbouring levels of one damage type resemble each other, and the
midpoints sit between levels already measured. The 8 new levels therefore add less evidence than 8 unrelated models would, and the p-values are probably too small.
The primary analysis has the same weakness, but adding midpoints makes the problem worse.

### Reading the two results together
- The primary result is always reported first, and the extended result separately under its label.
- If they agree, the pattern also holds with a finer set of levels. That is not a replication.
- If they disagree, the primary verdict stands and the difference is reported. A signal that meets the rule only in the extended set is an idea to test on new models.
- No correction is made for looking at both sets, which is one more reason the extended result is not a confirmation.

### When it runs
Once, on the CPU, after the primary analysis has been run and all 10 Block 4 models have finished. The script refuses to run earlier or twice. All 10 models are used,
unless one fails, which is reported.

**Code changed:** `src/bmdr/canary.py` (averages models of one level), `scripts/run_canary.py` (labels, `levels.csv`) and `tests/test_canary.py`. The primary analysis
has one model per level, so averaging changes nothing there. No run, damage, scoring, threshold or settings file changed.

## 10. The once-only rule for the canary analyses
**Recorded 26 December 2026, 08:23 EST.** This rule was approved on 25 December 2026, while Block 4 was running. It was written down here after Block 4 finished,
because nothing in the repo was edited during the run. No canary analysis had been attempted, and no canary correlation calculated, when this was recorded.

The rule applies separately to the primary (12-model) and the extended analysis.
1. **What counts as a run:** one that completed successfully, meaning all its result files are saved. `summary.json` is written last, so a complete `summary.json` marks
   completion. A crash after that, for example while printing to the screen, still counts as a run.
2. **What does not count:** the `--check` option, tests on made-up data, a refusal to start, and a crash before `summary.json` is complete.
3. **After a crash,** before any rerun, these are logged: time, commit, error message, reason for the rerun, and whether any result number had been saved or seen.
   **"Seen" includes numbers printed to the screen, not only saved ones.** Partial files are renamed and kept, never deleted.
4. **If a crash needs a code fix,** the fix is a new, logged commit, approved before the rerun. The signals, targets, success rule and random seed
   stay the same.
5. **An unwelcome or surprising result is never a reason to rerun.**
6. **If an error is found after a completed run,** the original result stays on record. A correction needs approval and is reported beside it,
   labelled as a correction.

**How the script enforces it.** `scripts/run_canary.py` logs every attempt, refusal, crash and completion in `results/stage3/canary_attempts.jsonl`. It prints no
result before completion. It refuses a completed analysis, even if its folder has been moved. After an unfinished attempt it refuses to start without `--reason` and
`--seen yes|no`, and also without `--fix-approved` if the commit has changed. The extended analysis starts only after the primary is complete. The script cannot judge
whether a reason is good, and the log is an ordinary file, so the rule still depends on people keeping to it.

**What is still open.** The detailed points in entries 7, 8 and 9 are being read and may be changed. The primary analysis runs only on
explicit approval. Any change to it is logged as made after the losses of the 12 planned models were known. Block 4 results were also known from this date on. They
do not enter the primary analysis, but they do enter the extended one, whose rules were fixed in entry 9 before Block 4 started.

**Code changed:** `scripts/run_canary.py` and `tests/test_canary.py`. The calculation itself (`src/bmdr/canary.py`) did not change.

## 11. Logging fix in the canary script
**Recorded 26 December 2026, 11:07 EST.** The fix was approved on 26 December 2026, on condition that it changes logging only. **Commit: `6987576`.**
No canary analysis had been attempted, and no canary correlation calculated, when this was recorded.

**Reason.** Entry 10 says the script logs every refusal. That was not true for two refusals of the extended analysis: when it is started before the primary
analysis is complete, and when it is started before all Block 4 models have finished. The script stopped correctly but left no line in `canary_attempts.jsonl`.

**Change.** Both refusals now go through the same logging step as the others. The checks, their order and their messages are the same. Nothing changed in the
signals, targets, success rule, Holm correction, seed or settings; `src/` and `configs/` are untouched.

**Checked on made-up data only.** The old and new scripts gave identical result files for the primary and the extended analysis, with the real numbers of shuffles
and resamples. A new test covers both refusals; it fails on the old code and passes on the new. All 131 tests pass.

**Still not logged:** a failure before the script reaches its logging step, such as a mistyped option or an unreadable settings file. No analysis starts in that case.

## 12. Two conservative sensitivity versions of the canary analysis
**Recorded 28 December 2026, 18:40 EST**, after the losses of all 22 damaged models were known, and before any canary analysis was run or any canary
correlation calculated.

**Reason.** Two choices in the success test are lenient: a positive correlation is needed in only two of the three damage types, and the shuffle test treats all levels
as interchangeable. These versions show how much a result depends on them. The first is stricter by design. The second usually is, but not always: its p-value can also come out smaller than
the main one. Having no verdict, neither gives a new way to succeed.

**They have no verdict.** The verdict comes only from the success rule of entry 4, which is unchanged. They are reported beside it, whatever they show.

1. **All three damage types positive.** For each signal: in how many types the correlation is above 0, and whether that is all three. For unrelated random data with
   four levels per type, all three are positive about 10% of the time, and at least two about 44%.
2. **Shuffle only within each damage type.** A loss moves only to another level of the same type. The measure is still the overall rank correlation. As before:
   100,000 shuffles, one-sided, with Holm correction over the five signals. This asks whether a signal follows the loss inside the types, not just between them.
3. **Correlation within each damage type,** for every signal, with a 95% interval from the same 2,000 resamples of people as the main analysis.
4. **Resamples left out** because a correlation does not exist (entry 8, point 3) are counted for every correlation: the within-type ones here, and the main ones as before.

**Details.**
- All of this uses the primary target and all lesions together, and is calculated in the same single run, for the primary and for the extended analysis.
- Points 1 and 2 cover the versions that get p-values: all models, and without collapsed models. Point 3 also covers the version without models not above chance.
- Levels are counted, not models. A type with fewer than three levels gets no correlation, because with two levels it could only be -1 or 1.

**Limits.** Four levels per type are very few: a correlation can then take only a few values, and its interval covers the choice of people, not of levels. In the primary set, three
of the four noise losses lie within the 1.43-point noise floor, so the sign for noise can depend on the order of differences too small to trust.

**Code changed:** `src/bmdr/canary.py` (two new functions; the existing ones are untouched), `scripts/run_canary.py` (saves `within_type.csv` and `conservative.csv`) and
`tests/test_canary.py`. No settings file changed. **Checked on made-up data only:** the old code (`162271c`) and the new code gave byte-identical `models.csv`, `correlations.csv` and
`verdict.csv` for the primary analysis, and the same plus `levels.csv` for the extended one. The conclusions were also the same. All 133 tests pass.

## 13. Acceptance of the detailed points, and approval of the primary canary analysis
**Recorded 28 December 2026, 19:11 EST**, before any canary analysis was run or any canary correlation calculated.

Entries 8, 9 and 12 have been read, and **all their detailed points are accepted as written, with no changes**. Running the primary
12-model analysis **once** was approved, under the rule of entry 10. The extended analysis is not approved to run yet.

## 14. Entries 7 and 10 were read after the primary canary run
**Recorded 28 December 2026, 19:21 EST**, after the primary canary analysis (completed 28 December 2026, 19:11:53 EST) and with its results known. This entry is not backdated.

Entries 7 and 10 were read **after** the primary run. Their detailed points were therefore **not accepted before it**; entry 13 covers only entries 8, 9 and 12.
In particular, the third version of the analysis, without models not above chance (item 7.4: entry 7, "Not above chance" means), **ran before that acceptance**.
That version is exploratory and has no verdict.

## 15. Fix: equal values ranked as different because of computer rounding
**Recorded 29 December 2026, 13:33 EST.** The fix was approved on 29 December 2026, tested on made-up data only. **Commit: `987baae`.** The primary analysis had been
completed (28 December 2026) and its results were known. The extended analysis had not been run.

**The bug.** Equal values must share a rank. The code compared decimal numbers exactly, but the same share, reached by adding numbers in a different order or by averaging
three draws, can differ around the 17th decimal. Such values then got different ranks. This is a computing error, not a choice of method.

**How it was found.** In the checks requested before the extended run. On made-up data, one noise draw was copied three times. That should change nothing, but
some numbers moved. The real files were then searched for split ties, using whole-number counts for the shares. No correlation was calculated on the real files.
The checks made after the primary run on 28 December missed this bug: they compared with scipy, which was given the same split values.

**What it affects**
- **Primary:** only intervals of two signals, in every target, size, version and damage type. A rank was wrong in 110 of the 2,000 resamples for `flagged_share` and in 15 for `mask_share`.
- **Extended (not run yet):** the main value of `flagged_share`, where 7 bits and noise 0.017 are truly equal; intervals of `flagged_share` (424 resamples) and
  `mask_share` (82); and intervals of every target, because the noise 0.3 losses are averages (1 resample for the primary target with all lesions, 19 to 78 for the others).

**What it does not affect**
- **Primary:** all correlations, p-values, Holm values and within-type correlations, because no rank is wrong when all 100 scans are used; the intervals of `recon_error`, `q99`
  and `q999`; and all losses, because each is a whole number divided by the same total.
- The Stage 2 results. They do not use this code.

**Why the primary verdict does not change.** Of the four parts of the success rule, only "interval above 0" uses resamples. A strict limit follows from the ranks of the signal
alone: in the two versions with a verdict, no resampled correlation can move by more than 0.096 for `flagged_share` or 0.068 for `mask_share`. If every resampled correlation moves by at most that much, so do
the interval limits. The lowest affected lower limits are 0.764 and 0.664, so the corrected ones are at least 0.66 and 0.59, still far above 0. This is an argument, not a rerun.
**The original primary result stays on record, unchanged.** Whether to report a corrected run beside it (entry 10, point 6) is a separate decision that has not been made.

**The fix.** `join_ties` in `src/bmdr/canary.py` sorts the values of the levels and groups neighbours that are at most 1e-12 apart; each group gets one value. Rounding to 12 decimals
was considered and rejected: it can separate two equal values that lie on either side of a rounding boundary. Grouping cannot. Values without a near-equal neighbour are not changed at all.
- **Can it join values that really differ?** Not for shares: they differ by at least 0.0000006 (one pixel of 4,978, over 100 scans and three draws). Not for losses: they are fractions of
  whole lesion counts, so they differ by far more. For the three signals that are not counts it is possible in principle, but the real files have no two levels between 0 and 1e-12 apart, in any resample.
- 1e-12 is a property of computer arithmetic, not a setting, so it stands in the code. `configs/default.yaml` and its fingerprint did not change.

**Every other place where the canary code compares decimal numbers**

| Place | Finding |
|---|---|
| Signal or loss equal for all levels; "no correlation exists" | **Had the same bug:** a constant signal with rounding differences got a correlation. Fixed by the grouping |
| Correlation at least 0.7; shuffled correlation at least as large as the real one | Safe: both already allow 1e-12 |
| Largest loss above the noise floor | Safe: already allows 1e-12. The largest loss is 0.476, the floor 0.0143 |
| Interval above 0; positive within a damage type | Safe: ranks are whole or half numbers, so a true zero comes out as exactly 0. Now tested |
| Holm p below 0.05 | Safe: with 100,000 shuffles and up to 5 tests, no p-value can equal 0.05 |
| Redrawn patients without a lesion | Safe: whole numbers |
| Detection above chance: lower limit above 0 | No tolerance, but the closest of the 22 models is 0.032 from 0. Not changed |
| Saved loss equals recalculated loss | Safe: already allows 1e-9 |

**Tests, on made-up data only.** Six new tests; all 139 pass. Four of them fail when the grouping is switched off. They cover: values on a rounding boundary; three copies of one draw give exactly
the same results as one; in the extended layout (22 models, 20 levels), the ranks in all resamples equal those from exact whole-number counts; a constant signal; true zeros; and primary
files that stay byte-identical. Separately, with the real settings, old and new code gave byte-identical primary files on three made-up sets without tied signals. On a set full of ties they differed, as they should.

**No rule, signal, target, success criterion or seed changed.** `scripts/run_canary.py` was not touched, so the once-only guard is the same.

## 16. A corrected primary canary run: design and written expectation
**Recorded 29 December 2026, 13:52 EST**, before any corrected run. Building this option was approved on 29 December 2026, **not running it**. **Commit: `28752bf`.**
The original primary result was known when this was written.

**What it is.** `python scripts/run_canary.py --primary-correction` repeats the primary 12-model analysis with the fix of entry 15. It is the correction described in entry 10, point 6:
**the original stays on record, unchanged, and the correction is reported beside it.** Every table it saves carries the label
"correction of the primary analysis (entry 15); the original stays on record".

### Written expectation, fixed before the run
- **May change:** only the interval limits (`low`, `high`) of `flagged_share` and `mask_share`, in `correlations.csv`, `verdict.csv` and `within_type.csv`. That covers every target, size, version and damage type.
- **Must be identical to the last digit:** every correlation, p-value, Holm value and within-type correlation; the intervals of the other three signals; each part of the success rule and each verdict; the
  conservative versions; the counts of resamples left out; and all values per model.
- **Why the counts cannot change:** a whole-number check found no resample in which all levels, or all levels of one damage type, are equal in either signal. No correlation was calculated.
- For the primary target with all lesions, in the two versions with a verdict, no overall limit should move by more than 0.096 (`flagged_share`) or 0.068 (`mask_share`), as shown in entry 15. The script does not
  test this; it is checked by hand after the run.
- **If anything else changes,** the script saves the result, lists each unexpected change and says STOP. It is then reported before any use.

### When it may start
The script refuses, and logs the refusal, unless all of these hold:
1. `configs/primary_correction.json` exists and is committed. **It does not exist yet. It is written only when the run is approved.** It holds the analysis name, the entry (15), the fix commit,
   the approved code commit, the checksum of the original `summary.json`, and who approved it and when.
2. The fix commit is `987baae`. This is fixed in the script, so the file cannot approve any other correction.
3. All of `src/`, `scripts/run_canary.py` and `configs/default.yaml` are exactly as in the approved code commit, and nothing is uncommitted.
4. The original is complete, its files match their checksums, and it is the one named in the approval.
5. The 12 models, the settings and all 61 recorded input checksums are the same as in the original.

**Limit.** The original run did not record checksums of two files it also read: `lesions.csv` and `slices.csv` of the undamaged model. They match the backup made on 28 December 2026 at 19:12, just after that
run, and will be compared with it again by hand before a corrected run.

### Once only
- It has its own folder, `results/stage3/canary_primary_correction/`, and its own name in the log. It may be completed once. A new approval file does not reopen it. Crashes follow entry 10.
- The original folder is only read. Its checksums are checked again before the correction counts as complete.
- `--primary` and `--extension` keep their own rules. A correction does not reopen the primary, and does not count as the primary for the extended analysis.
- `comparison.csv` holds every saved value of both runs, the difference, and whether it was allowed to change.
- As in entry 10, the log and the approval file are ordinary files, so the rule still depends on people keeping to it.

**Checked on made-up data only.** Five new tests; all 144 pass. They cover 14 refusals for a missing, uncommitted, wrong or outdated approval; changed inputs or a changed original; no second correction, even with
a new approval or a moved folder; an original folder that is not rewritten; unexpected changes being listed; and the other two guards. Separately, on four made-up sets with the real settings, the script
before and after this change gave byte-identical tables for the primary and the extended analysis.

**No rule, signal, target or seed changed.** `src/` and `configs/default.yaml` were not touched.

## 17. The corrected primary canary run: result
**Recorded 29 December 2026, 14:48 EST**, after the corrected run, and also after the extended analysis had been run and its results were known (entry 18). This entry is not backdated.

**Reason for this entry.** Entry 10, point 6, asks that a correction is reported beside the original and labelled as a correction. Entry 16 fixed the expectation; this entry records what happened.

**The run.** 29 December 2026, 13:58:19 to 13:58:24 EST, completed at the first attempt. It ran once, from commit `fea4aac`, which holds the approval (`configs/primary_correction.json`), with the
code of `28752bf` and the design of entry 16.

**Before the run.** The original primary run had recorded no checksums for two input files, `lesions.csv` and `slices.csv` of the undamaged model. Both were compared with the backup of 28 December 2026, 19:12, and
match byte for byte.

**The written expectation of entry 16 held.**
- 13 of 1,445 saved values changed. All are interval limits of `flagged_share` or `mask_share` (mask area). The largest change is 0.0015.
- One changed limit is saved in two files, so the 13 values are 12 different limits.
- Identical to the last digit: all correlations, p-values, Holm values, within-type correlations and counts of resamples left out.
- All five verdicts are unchanged: 5 of 5 signals meet the success rule, with all 12 models and without the collapsed model.
- For the primary target with all lesions, one limit changed: the upper limit for `mask_share` with all 12 models, from 0.9507 to 0.9493. The limits named in entry 16 were 0.096 and 0.068 (included because entry 16
  asked for this check by hand).

**Status.** The original primary result stays on record, unchanged, in `results/stage3/canary_primary/`. The correction sits beside it in `results/stage3/canary_primary_correction/`, labelled as a correction
(entry 10, point 6). Every value of both runs, with the difference, is in `comparison.csv` there (referred to, not copied here).

## 18. The extended canary analysis: result
**Recorded 29 December 2026, 14:48 EST**, after the run and with its results known. This entry is not backdated.

**Label: pre-declared after seeing Blocks 1 to 3, not a second confirmation** (entry 9). It does not change the primary result.

**Reason for this entry.** Entry 9 asks that the extended result is reported separately under its label. This entry also records that the order of steps slipped.

**The run.** 29 December 2026, 14:41:57 to 14:42:04 EST, completed at the first attempt. It ran once, from commit `fea4aac`. The analysis code is that of `28752bf` (checked with git; no code changed between the two).

### A sequencing slip
**Entry 17 should have been recorded and committed before this run, and was not.** This step was missed.
Rules, signals, targets, seed and code were not affected, and the once-only guards held.

### Checks before the run, without correlations
- **5 bits:** the five signal values were recomputed independently from the saved per-scan files, with plain Python. All five match the saved values; the largest gap is 0.0000000002.
- **Models and levels:** 22 different models form 20 levels: 6 quantization, 7 pruning and 7 noise. The three noise 0.3 draws form one averaged level. No model failed.
- **Inputs:** all 113 input files were unchanged. They were compared with the checksums of the backup of 26 December 2026, 08:25, the first after Block 4.

### Results
Primary target, all lesions together. Rounded to three decimals, Holm p to five, within-type correlations to two.

**All 22 models, 20 levels: 5 of 5 signals meet the rule**

| Signal | Correlation | 95% interval | Holm p | Within quantization / pruning / noise | Meets the rule |
|---|---|---|---|---|---|
| `recon_error` | 0.803 | 0.758 to 0.906 | 0.00008 | 0.66 / 0.88 / 0.13 | Yes |
| `q99` | 0.817 | 0.728 to 0.904 | 0.00006 | 0.77 / 0.88 / 0.22 | Yes |
| `q999` | 0.852 | 0.737 to 0.919 | 0.00005 | 0.66 / 0.88 / 0.22 | Yes |
| `flagged_share` | 0.850 | 0.761 to 0.935 | 0.00005 | 0.83 / 0.94 / 0.23 | Yes |
| `mask_share` | 0.748 | 0.699 to 0.898 | 0.00015 | 0.66 / 0.86 / 0.25 | Yes |

**Without the collapsed model (pruning 70%), 21 models, 19 levels: 5 of 5 signals meet the rule**

| Signal | Correlation | 95% interval | Holm p | Within quantization / pruning / noise | Meets the rule |
|---|---|---|---|---|---|
| `recon_error` | 0.775 | 0.723 to 0.894 | 0.00030 | 0.66 / 0.99 / 0.13 | Yes |
| `q99` | 0.792 | 0.689 to 0.892 | 0.00030 | 0.77 / 0.99 / 0.22 | Yes |
| `q999` | 0.832 | 0.698 to 0.910 | 0.00005 | 0.66 / 0.99 / 0.22 | Yes |
| `flagged_share` | 0.828 | 0.725 to 0.928 | 0.00008 | 0.83 / 0.99 / 0.23 | Yes |
| `mask_share` | 0.710 | 0.653 to 0.884 | 0.00044 | 0.66 / 0.90 / 0.25 | Yes |

**Without the five models not above chance, 17 models, 15 levels: exploratory, no p-values and no verdict.** Every correlation is below 0.7.

| Signal | Correlation | 95% interval |
|---|---|---|
| `recon_error` | 0.543 | 0.438 to 0.786 |
| `q99` | 0.580 | 0.372 to 0.786 |
| `q999` | 0.662 | 0.391 to 0.821 |
| `flagged_share` | 0.653 | 0.445 to 0.859 |
| `mask_share` | 0.419 | 0.305 to 0.774 |

**Conservative versions (entry 12), no verdict**
- The correlation is positive in all three damage types for every signal, with all models and without the collapsed model.
- Shuffled only within damage types: Holm p is 0.0071 for every signal with all models, and 0.0121 for every signal without the collapsed model.

**Checks after the run.** The 40 saved correlations of the version with all models match scipy, calculated from the saved level values (largest difference 2e-16). The 12 planned models have exactly the same values as in the
primary. No resample was left out of the main correlations. The original primary files are unchanged.

The secondary target, the lesion sizes, the within-type intervals and the separate noise 0.3 draws are in `results/stage3/canary_extension/` (referred to, not copied here).

### Cautions
- **Noise is weak.** With all models, its within-type correlations are 0.13 to 0.25, and all five intervals include 0. Six of the seven noise losses are within the 1.43-point noise floor.
- **The p-values are probably too small,** because neighbouring levels resemble each other (entry 9).
- **It is not independent of the primary:** it contains the same 12 models.

## 19. The scripts can be rerun by anyone: commit, approval and once-only checks removed
**Recorded 30 December 2026, 12:23 EST**, with all results known. Decided on 30 December 2026.

**Reason.** The study must be reproducible from a copy of the repo, the public data and the model weights. The checks tied the scripts to commits and result files that only the original computer has.

**This ends the enforcement in entries 10 and 16.** The original results stay the results of record, unchanged, in `results/original/`. **A new run is a reproduction, not a second confirmation,**
and is labelled so. It does not change any verdict.

**Removed:** every use of git in the scripts, the approval file check, the once-only rule, the attempt log, the option `--primary-correction`, the pause after the noise-floor check (now a warning) and the pause
at low disk space (now a warning). `configs/primary_correction.json` is kept as a record; nothing reads it.

**Only a warning now:** another number of ATLAS or DLBS scans, another SqueezeNet file, and Stage 2 models made with other settings. Scans that cannot be used are left out and listed.

**Kept:** the checksum of the AutoDDPM weights; no training scan in the test groups; calibration scans separate from test scans; the same scans and lesions for every model (without these, a mix-up would give
wrong numbers without an error).

**The original results were moved (30 December 2026).** `stage1/`, `stage2/`, `stage3/` and `stage2_dry_run/` went from `results/` to `results/original/`, so that they are easy to tell from `results/rerun/`.
Every moved file has the same checksum as before. Earlier entries and the reports name the old place: read `results/stage2/` there as `results/original/stage2/`, and the same for the others.

**Added**
- New results go to `results/rerun/`.
- Finished Stage 1 and Stage 2 results are not made again until someone removes them. Each gets a `manifest.json` with what it was made from, including the internal threshold, and a checksum of every file.
- The canary script never replaces the original study's results.
- Before a Stage 2 block starts, the settings, weights, scans and internal threshold recorded for Stage 1 and for the finished Stage 2 models are compared with the current ones. On a difference or a missing
  record it asks whether to continue, and it stops if nobody can answer. The threshold must be exactly equal (saving does not change the number, and saved batches need an exact match too).

**No calculation, setting, signal, target, success rule or seed changed.** Checked with the old and the new code:
- Stage 1 and Block 2, scored again from copies of the saved batches: all 48 tables and the internal thresholds are the same, apart from the removed commit columns. The model was not run again.
- Endpoints from the saved Stage 2 tables, and the figures from the original results: byte-identical.
- Prepared ATLAS and DLBS slices: identical (DLBS from the saved alignments).
- Canary analyses: the same tables on made-up data, apart from the label. They were not run on the real results.
