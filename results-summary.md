# Results summary

How does damaging the weights of a diffusion-based anomaly detector (AutoDDPM) change the brain lesions it finds, and can healthy scans alone warn that detection has got worse?

This page summarizes the original study, saved in `results/original/`. Rules and dated decisions are in [docs/DECISIONS.md](docs/DECISIONS.md); steps to reproduce are in [INSTRUCTIONS.md](INSTRUCTIONS.md).

## Main findings

1. **The undamaged detector is modest.** It finds 47.6% of 698 lesions, against 14.8% expected by chance. It finds 34.1% of small lesions.
2. **Mild damage did little; harsher quantization and pruning broke the detector.** After resetting the threshold, detection stays at 46 to 48% down to 5 bits, then falls to 15.9% at 4 bits. Pruning costs 3.3 points at 10%, and leaves almost nothing from 40% on.
3. **Weight noise did much less harm.** Up to 0.17 of each tensor's spread, no loss was shown. At 0.3, three random draws lose 3.4, 7.4 and 4.4 points.
4. **With the original threshold, a broken model can look better.** At 70% pruning it "finds" 93.7% of lesions, but flags 48% of healthy brain. Resetting the threshold brings false alarms back to normal and shows the loss.
5. **All five healthy-scan warning signals met the success rule fixed in advance,** with rank correlations of 0.82 to 0.89 with detection lost. They mostly separate broken models from working ones, and are weak for weight noise.

## Setup

| Item | Used |
|---|---|
| Lesion scans | ATLAS R2.0: 431 patients, 698 lesions, one 128x128 slice each |
| Healthy scans | Dallas Lifespan (DLBS), aged 50+: 40 to reset the internal threshold, 50 to set detection thresholds, 100 to measure false alarms |
| Damage | Quantization (rounding weights to fewer bits), pruning (setting the smallest weights to zero), weight noise (as a share of each tensor's standard deviation) |
| Models | 3 undamaged runs, 12 planned damaged models, 10 extension models |

- **Found:** at least 10% of a lesion's pixels are flagged.
- **Threshold:** set to flag at most 1% of healthy pixels inside a fixed brain oval. **Kept** means every model uses the undamaged threshold; **recalibrated** means it is reset for each model on the 50 healthy scans. The figures call these policy (a) and policy (b).
- **Intervals** are 95% and resample whole patients. Changes are damaged minus undamaged, in percentage points.
- **Noise floor:** the largest difference between any two of the three undamaged runs, which differ only in random sampling. **Bold** means beyond the noise floor. For changes in detection and false alarms, the interval must also exclude 0.
- **† marks an extension model**, chosen after some earlier results were known.

![Figure 1. How the detector works](results/original/stage3/figures/figure_1_how_it_works.png)

**Figure 1. How the detector works.** A schematic on a made-up slice, not a patient scan or model output. The detector rebuilds a scan as if it were healthy and flags where the two differ.

## Stage 1: the undamaged model

| Lesion size | Lesions | Found | 95% interval | Found by chance (another patient's map) |
|---|---|---|---|---|
| All | 698 | 47.6% | 43.9 to 51.2% | 14.8% |
| Small (under 71 pixels) | 458 | 34.1% | 29.7 to 38.7% | 13.3% |
| Medium (71-569) | 190 | 75.3% | 68.9 to 81.5% | 17.4% |
| Large (570 or more) | 50 | 66.0% | 52.0 to 78.0% | 18.2% |

- **False alarms:** 1.2% of healthy pixels are flagged on the 100 test scans, and 3.5% of non-lesion pixels in ATLAS.
- **Mirror check:** the matching spot on the other side of the same brain is "found" 5.3% of the time.
- **A stricter rule finds far fewer:** 15.5% of lesions have at least half of their pixels flagged.
- **Brightness scaling matters:** scaling by the whole slice, as in the AutoDDPM paper, finds 33.0% instead of 47.6%.

## Stage 2: damaged models

### Random variation (noise floor, percentage points)

| Measure | Threshold | All | Small | Medium | Large |
|---|---|---|---|---|---|
| Change in lesions found | Kept | 1.7 | 2.4 | 3.2 | 14.0 |
| Change in lesions found | Recalibrated | 1.4 | 1.7 | 4.2 | 10.0 |
| Lesions lost, or gained | Kept | 7.4 | 7.4 | 8.4 | 22.0 |
| Lesions lost, or gained | Recalibrated | 7.6 | 7.2 | 8.9 | 20.0 |

The noise floor for healthy pixels flagged is 0.17 points. Overall detection is steady between undamaged runs, but single decisions are not: two runs disagree on 13 to 14% of lesions.

![Figure 14. How much the undamaged model differs from itself](results/original/stage3/figures/figure_14_noise_floor.png)

**Figure 14. How much the undamaged model differs from itself.** Three runs of the same model with different random sampling, recalibrated.

### Threshold recalibrated

This is the fairer comparison, because false alarms are similar for every model.

| Model | Threshold | Lesions found | Change (points) | Healthy pixels flagged | Found by chance |
|---|---|---|---|---|---|
| Undamaged | 0.047 | 47.6% |  | 1.21% | 14.8% |
| 8 bits | 0.047 | 47.7% | +0.1 (-0.3 to +0.7) | 1.21% | 14.7% |
| 7 bits † | 0.046 | 47.3% | -0.3 (-0.9 to +0.2) | 1.22% | 15.1% |
| 6 bits | 0.047 | 46.3% | -1.3 (-2.4 to -0.4) | 1.22% | 14.2% |
| 5 bits † | 0.046 | 48.0% | +0.4 (-0.6 to +1.4) | 1.19% | 14.9% |
| 4 bits | 0.072 | 15.9% | **-31.7 (-35.3 to -28.2)** | 1.14% | 7.2% |
| 3 bits | 0.130 | 4.3% | **-43.3 (-47.0 to -39.4)** | 1.13% | 17.6% |
| Pruning 10% | 0.045 | 44.3% | **-3.3 (-4.8 to -1.8)** | 1.22% | 13.7% |
| Pruning 20% † | 0.070 | 38.7% | **-8.9 (-11.2 to -6.7)** | 1.35% | 13.7% |
| Pruning 30% | 0.158 | 14.5% | **-33.1 (-36.6 to -29.9)** | 1.19% | 7.4% |
| Pruning 40% † | 0.308 | 0.3% | **-47.3 (-50.9 to -43.6)** | 1.11% | 4.2% |
| Pruning 50% | 0.457 | 0.0% | **-47.6 (-51.2 to -43.9)** | 1.09% | 2.7% |
| Pruning 60% † | 0.670 | 0.0% | **-47.6 (-51.2 to -43.9)** | 1.11% | 2.8% |
| Pruning 70% (collapsed) | 0.691 | 0.1% | **-47.4 (-51.0 to -43.7)** | 1.13% | 3.0% |
| Noise 0.01 | 0.047 | 47.7% | +0.1 (-0.3 to +0.7) | 1.21% | 14.7% |
| Noise 0.017 † | 0.047 | 48.1% | +0.6 (0.0 to +1.3) | 1.21% | 14.7% |
| Noise 0.03 | 0.046 | 48.1% | +0.6 (-0.1 to +1.4) | 1.21% | 14.6% |
| Noise 0.055 † | 0.047 | 48.3% | +0.7 (-0.3 to +1.7) | 1.21% | 14.5% |
| Noise 0.1 | 0.047 | 48.9% | +1.3 (-0.1 to +2.7) | 1.21% | 14.3% |
| Noise 0.17 † | 0.051 | 48.0% | +0.4 (-1.4 to +2.3) | 1.24% | 13.9% |
| Noise 0.3, draw 0 | 0.069 | 44.1% | **-3.4 (-5.5 to -1.1)** | 1.32% | 12.7% |
| Noise 0.3, draw 1 † | 0.066 | 40.1% | **-7.4 (-9.9 to -5.1)** | 1.34% | 12.6% |
| Noise 0.3, draw 2 † | 0.064 | 43.1% | **-4.4 (-6.5 to -2.3)** | 1.28% | 13.1% |

Five models are no better than chance here: 3 bits, and pruning at 40, 50, 60 and 70%. "Collapsed" means the model's rebuilt healthy brains barely resemble the input (median correlation below 0.2).

![Figure 2. Lesions found at each damage level](results/original/stage3/figures/figure_2_lesions_found.png)

**Figure 2. Lesions found at each damage level.** Change from the undamaged model with each threshold. The grey band is the noise floor.

![Figure 11. Lesions found beyond chance and beyond the mirror check](results/original/stage3/figures/figure_11_beyond_chance_and_mirror.png)

**Figure 11. Lesions found beyond chance and beyond the mirror check.** After recalibration. An interval that reaches or lies below zero means no detection beyond that check.

![Figure 12. Lesions found under two overlap rules](results/original/stage3/figures/figure_12_overlap_rule.png)

**Figure 12. Lesions found under two overlap rules.** At least 10% of the lesion flagged (main rule) or at least 50% (stricter), after recalibration.

![Figure 15. False regions per healthy slice](results/original/stage3/figures/figure_15_false_regions.png)

**Figure 15. False regions per healthy slice.** Separate regions flagged by mistake, after recalibration. Heavy pruning breaks a similar flagged area into many more regions.

### Threshold kept

A higher share of lesions found is **not** better detection when more healthy brain is flagged too.

| Model | Weight change | Lesions found | Change (points) | Healthy pixels flagged | Change (points) |
|---|---|---|---|---|---|
| Undamaged | 0% | 47.6% |  | 1.21% |  |
| 8 bits | 1.0% | 47.9% | +0.3 (0.0 to +0.7) | 1.22% | 0.00 (-0.01 to +0.01) |
| 7 bits † | 2.0% | 47.1% | -0.4 (-1.2 to +0.1) | 1.21% | -0.01 (-0.02 to +0.01) |
| 6 bits | 4.0% | 46.7% | -0.9 (-1.8 to 0.0) | 1.24% | +0.03 (+0.01 to +0.05) |
| 5 bits † | 8.4% | 48.0% | +0.4 (-0.6 to +1.4) | 1.18% | -0.03 (-0.06 to 0.00) |
| 4 bits | 17.9% | 28.7% | **-18.9 (-22.3 to -15.8)** | 3.13% | **+1.92 (+1.71 to +2.14)** |
| 3 bits | 40.8% | 42.7% | -4.9 (-9.8 to +0.1) | 14.71% | **+13.49 (+12.50 to +14.63)** |
| Pruning 10% | 2.1% | 43.4% | **-4.2 (-5.8 to -2.6)** | 1.16% | -0.05 (-0.10 to -0.01) |
| Pruning 20% † | 6.1% | 54.0% | **+6.4 (+4.4 to +8.6)** | 3.49% | **+2.28 (+2.09 to +2.47)** |
| Pruning 30% | 11.3% | 63.0% | **+15.5 (+12.2 to +18.9)** | 16.94% | **+15.73 (+15.20 to +16.22)** |
| Pruning 40% † | 17.7% | 80.8% | **+33.2 (+28.9 to +37.9)** | 42.47% | **+41.25 (+40.60 to +41.89)** |
| Pruning 50% | 25.2% | 90.8% | **+43.3 (+39.4 to +47.4)** | 45.87% | **+44.66 (+44.21 to +45.06)** |
| Pruning 60% † | 33.9% | 92.8% | **+45.3 (+41.5 to +49.1)** | 48.45% | **+47.24 (+46.94 to +47.52)** |
| Pruning 70% (collapsed) | 44.1% | 93.7% | **+46.1 (+42.4 to +50.1)** | 48.28% | **+47.06 (+46.79 to +47.35)** |
| Noise 0.01 | 1.0% | 47.7% | +0.1 (-0.3 to +0.7) | 1.21% | 0.00 (-0.01 to +0.01) |
| Noise 0.017 † | 1.7% | 48.1% | +0.6 (0.0 to +1.3) | 1.21% | -0.01 (-0.02 to +0.01) |
| Noise 0.03 | 3.0% | 48.1% | +0.6 (-0.1 to +1.4) | 1.21% | -0.01 (-0.03 to +0.01) |
| Noise 0.055 † | 5.5% | 48.3% | +0.7 (-0.3 to +1.7) | 1.21% | 0.00 (-0.03 to +0.03) |
| Noise 0.1 | 10.0% | 49.3% | +1.7 (+0.6 to +3.0) | 1.26% | +0.04 (0.00 to +0.09) |
| Noise 0.17 † | 17.0% | 49.9% | **+2.3 (+0.7 to +4.0)** | 1.51% | **+0.30 (+0.22 to +0.38)** |
| Noise 0.3, draw 0 | 30.0% | 56.0% | **+8.5 (+6.2 to +10.8)** | 3.13% | **+1.92 (+1.70 to +2.13)** |
| Noise 0.3, draw 1 † | 30.0% | 53.4% | **+5.9 (+3.5 to +8.3)** | 2.95% | **+1.74 (+1.55 to +1.93)** |
| Noise 0.3, draw 2 † | 30.0% | 52.4% | **+4.9 (+2.9 to +6.9)** | 2.61% | **+1.40 (+1.22 to +1.58)** |

![Figure 3. Lesions found and false alarms, threshold kept](results/original/stage3/figures/figure_3_found_and_false_alarms.png)

**Figure 3. Lesions found and false alarms, threshold kept.** At 50% pruning, 91% of lesions are "found" while 46% of healthy brain is flagged.

![Figure 10. Detection against false alarms](results/original/stage3/figures/figure_10_detection_and_false_alarms.png)

**Figure 10. Detection against false alarms.** The two panels use different horizontal scales.

### Lesions found by size, recalibrated

| Model | Small (458) | Medium (190) | Large (50) |
|---|---|---|---|
| Undamaged | 34.1% | 75.3% | 66.0% |
| 8 bits | 34.3% | 75.3% | 66.0% |
| 7 bits † | 33.8% | 74.7% | 66.0% |
| 6 bits | 33.0% | 73.7% | 64.0% |
| 5 bits † | 34.9% | 74.7% | 66.0% |
| 4 bits | **12.7%** | **25.3%** | **10.0%** |
| 3 bits | **4.6%** | **4.7%** | **0.0%** |
| Pruning 10% | **31.9%** | **70.5%** | 58.0% |
| Pruning 20% † | **28.8%** | **63.7%** | **34.0%** |
| Pruning 30% | **12.0%** | **22.6%** | **6.0%** |
| Pruning 40% † | **0.2%** | **0.5%** | **0.0%** |
| Pruning 50% | **0.0%** | **0.0%** | **0.0%** |
| Pruning 60% † | **0.0%** | **0.0%** | **0.0%** |
| Pruning 70% (collapsed) | **0.2%** | **0.0%** | **0.0%** |
| Noise 0.01 | 34.1% | 75.3% | 68.0% |
| Noise 0.017 † | 34.5% | 75.8% | 68.0% |
| Noise 0.03 | 34.7% | 75.3% | 68.0% |
| Noise 0.055 † | 34.7% | 75.3% | 70.0% |
| Noise 0.1 | 35.4% | 76.3% | 68.0% |
| Noise 0.17 † | 34.3% | 76.3% | 66.0% |
| Noise 0.3, draw 0 | **30.3%** | 73.7% | 58.0% |
| Noise 0.3, draw 1 † | **28.4%** | **64.7%** | 54.0% |
| Noise 0.3, draw 2 † | **29.3%** | 71.1% | 64.0% |

There are only 50 large lesions, so only very large changes stand out there.

![Figure 5. Lesions found by size, recalibrated](results/original/stage3/figures/figure_5_lesion_size.png)

**Figure 5. Lesions found by size, recalibrated.** Intervals are wide for the 50 large lesions.

### Lesions lost and gained (% of all lesions)

| Model | Lost, kept | Gained, kept | Lost, recalibrated | Gained, recalibrated |
|---|---|---|---|---|
| 8 bits | 0.0 | 0.3 | 0.1 | 0.3 |
| 7 bits † | 0.6 | 0.1 | 0.4 | 0.1 |
| 6 bits | 1.1 | 0.3 | 1.6 | 0.3 |
| 5 bits † | 0.7 | 1.1 | 0.7 | 1.1 |
| 4 bits | **21.3** | 2.4 | **32.2** | 0.6 |
| 3 bits | **23.6** | **18.8** | **44.7** | 1.4 |
| Pruning 10% | 4.6 | 0.4 | 3.7 | 0.4 |
| Pruning 20% † | 1.3 | **7.7** | **9.9** | 1.0 |
| Pruning 30% | 2.3 | **17.8** | **33.2** | 0.1 |
| Pruning 40% † | 5.0 | **38.3** | **47.3** | 0.0 |
| Pruning 50% | 1.1 | **44.4** | **47.6** | 0.0 |
| Pruning 60% † | 0.3 | **45.6** | **47.6** | 0.0 |
| Pruning 70% (collapsed) | 0.1 | **46.3** | **47.6** | 0.1 |
| Noise 0.01 | 0.1 | 0.3 | 0.1 | 0.3 |
| Noise 0.017 † | 0.1 | 0.7 | 0.1 | 0.7 |
| Noise 0.03 | 0.3 | 0.9 | 0.3 | 0.9 |
| Noise 0.055 † | 0.6 | 1.3 | 0.6 | 1.3 |
| Noise 0.1 | 0.4 | 2.1 | 0.9 | 2.1 |
| Noise 0.17 † | 1.3 | 3.6 | 2.6 | 3.0 |
| Noise 0.3, draw 0 | 1.0 | **9.5** | 5.7 | 2.3 |
| Noise 0.3, draw 1 † | 2.1 | **8.0** | **9.5** | 2.0 |
| Noise 0.3, draw 2 † | 1.3 | 6.2 | 6.6 | 2.1 |

![Figure 8. Lesions lost and gained](results/original/stage3/figures/figure_8_lesions_lost_and_gained.png)

**Figure 8. Lesions lost and gained.** The grey band is the noise floor for one direction. The dashed line (20.2%) counts lesions whose decision differs in any of the three undamaged runs.

### What stands out

- **The size of the weight change does not predict the harm by itself.** Noise 0.17 and 40% pruning change the weights by about the same amount (17.0% and 17.7%). After recalibration the first finds 48.0% of lesions, the second 0.3%.
- **Recalibration controls false alarms but does not repair a badly damaged model.**
- **Exploratory:** heavily quantized and pruned models rebuild healthy brain too dark, which could hide dark lesions. Noise 0.3 loses detection without clear darkening, so this cannot explain every loss. It was not tested directly.

![Figure 4. Size of the weight change and detection lost](results/original/stage3/figures/figure_4_weight_change_and_loss.png)

**Figure 4. Size of the weight change and detection lost.** Exploratory. Similar weight changes can cost very different amounts of detection.

![Figure 7. Weight change by layer](results/original/stage3/figures/figure_7_weight_change_by_layer.png)

**Figure 7. Weight change by layer.** Exploratory. Shows where the change sits for three models with a similar total change, not that it causes the loss.

## Stage 3: can healthy scans warn of lost detection?

Five signals were measured on the 100 healthy test scans and compared with detection lost after recalibration. A signal succeeds if its rank correlation is at least 0.7 with an interval above 0, its Holm-corrected p is below 0.05, and the correlation is positive in at least two of the three damage types.

### Primary analysis: 12 planned models

**5 of 5 signals met the rule.**

| Signal | Correlation | 95% interval | Holm p | Within quantization / pruning / noise | Meets the rule |
|---|---|---|---|---|---|
| Reconstruction error | 0.87 | 0.83 to 0.93 | 0.0013 | 1.00 / 0.80 / 0.20 | Yes |
| 99th percentile score | 0.87 | 0.75 to 0.92 | 0.0013 | 1.00 / 0.80 / 0.40 | Yes |
| 99.9th percentile score | 0.86 | 0.77 to 0.93 | 0.0013 | 1.00 / 0.80 / 0.20 | Yes |
| Share flagged | 0.89 | 0.81 to 0.96 | 0.00080 | 1.00 / 0.80 / 0.20 | Yes |
| Internal mask area | 0.82 | 0.74 to 0.95 | 0.0013 | 1.00 / 1.00 / 0.40 | Yes |

These are the corrected values. A fix for tied values changed 13 of 1,445 saved numbers, all interval limits, by at most 0.0015. No correlation, p-value or verdict changed. The uncorrected result is kept in `canary_primary/`.

### Extended analysis: 22 models at 20 levels

**Pre-declared after seeing Blocks 1 to 3, not a second confirmation.** It includes the 12 primary models. 5 of 5 signals met the same rule.

| Signal | Correlation | 95% interval | Holm p | Within quantization / pruning / noise | Meets the rule |
|---|---|---|---|---|---|
| Reconstruction error | 0.80 | 0.76 to 0.91 | 0.00008 | 0.66 / 0.88 / 0.13 | Yes |
| 99th percentile score | 0.82 | 0.73 to 0.90 | 0.00006 | 0.77 / 0.88 / 0.22 | Yes |
| 99.9th percentile score | 0.85 | 0.74 to 0.92 | 0.00005 | 0.66 / 0.88 / 0.22 | Yes |
| Share flagged | 0.85 | 0.76 to 0.93 | 0.00005 | 0.83 / 0.94 / 0.23 | Yes |
| Internal mask area | 0.75 | 0.70 to 0.90 | 0.00015 | 0.66 / 0.86 / 0.25 | Yes |

![Figure 6. Healthy-scan signals and detection lost](results/original/stage3/figures/figure_6_canary_signals.png)

**Figure 6. Healthy-scan signals and detection lost.** Top: primary analysis. Bottom: extended analysis. The grey zone holds the models no better than chance. Starred labels were picked out after the results were known.

![Figure 9. Healthy-scan signals and detection lost, one dot per model](results/original/stage3/figures/figure_9_canary_scatter.png)

**Figure 9. Healthy-scan signals and detection lost, one dot per model.** Exploratory view of all 22 models, with the three noise 0.3 draws shown separately.

### How much depends on the broken models?

| Signal | Primary: without collapsed (11 models) | Primary: without chance-level (9 models) | Extended: without collapsed (19 levels) | Extended: without chance-level (15 levels) |
|---|---|---|---|---|
| Reconstruction error | 0.84 (0.78 to 0.91) | 0.71 (0.60 to 0.84) | 0.78 (0.72 to 0.89) | 0.54 (0.44 to 0.79) |
| 99th percentile score | 0.83 (0.68 to 0.91) | 0.71 (0.43 to 0.85) | 0.79 (0.69 to 0.89) | 0.58 (0.37 to 0.79) |
| 99.9th percentile score | 0.83 (0.71 to 0.92) | 0.70 (0.48 to 0.87) | 0.83 (0.70 to 0.91) | 0.66 (0.39 to 0.82) |
| Share flagged | 0.87 (0.76 to 0.95) | 0.78 (0.58 to 0.93) | 0.83 (0.72 to 0.93) | 0.65 (0.45 to 0.86) |
| Internal mask area | 0.77 (0.66 to 0.94) | 0.59 (0.40 to 0.90) | 0.71 (0.65 to 0.88) | 0.42 (0.30 to 0.77) |

- **Without the collapsed model,** all five signals still meet the rule in both analyses.
- **Without the models at chance level,** correlations are lower, and in the extended set all are below 0.7. This version is exploratory and has no verdict.
- **Weight noise is the weak spot.** Its within-type correlations are 0.20 to 0.40 in the primary analysis and 0.13 to 0.25 in the extended one, where all five intervals include 0. Most noise losses are within the noise floor.
- **Examples picked out afterwards (exploratory):** 10% pruning lost detection beyond the noise floor with almost no signal. In the primary set, 4 bits and noise 0.3 gave nearly the same value on three signals but lost 31.7 and 3.4 points.

![Figure 13. Healthy-scan signals, scan by scan](results/original/stage3/figures/figure_13_healthy_signals.png)

**Figure 13. Healthy-scan signals, scan by scan.** Exploratory. Each dot is one of the 100 healthy test scans.

## Limits

- **One detector, one lesion dataset, one slice per scan.** Healthy and lesion scans come from different scanners.
- **The noise floor rests on three runs.** "Not beyond the noise floor" means no change was shown, not that there is none.
- **Few models:** one per level except noise 0.3. Neighbouring levels resemble each other, so the p-values are probably too small, especially in the extended analysis.
- **Stage 2 gives no p-values** and does not correct for looking at many models.
- **Damage was simulated on the weights.** Nothing was retrained, and speed and memory were not measured.
- **The signals cannot see damage that leaves healthy scans unchanged.**
- **The Stage 1 rates are not directly comparable with the AutoDDPM paper,** which uses another measure and another ATLAS set.

## Where the numbers come from

All paths are inside `results/original/`. The figures on this page are linked from there, so they only show when that folder is present beside this file.

| Results | Files |
|---|---|
| Stage 1 | `stage1/lesions_summary.csv`, `stage1/false_alarms.csv` |
| Noise floor | `stage2/endpoint_floor.csv`, `stage2/noise_floor.csv` |
| Damaged models | `stage2/endpoints.csv`, and `summary_lesions.csv`, `summary_false_alarms.csv` and `thresholds.csv` in each model folder |
| Primary analysis | `stage3/canary_primary_correction/`, `stage3/canary_primary/` |
| Extended analysis | `stage3/canary_extension/` |
| Figures | `stage3/figures/`, with a CSV of the plotted values beside each image |

Detailed reports: [Stage 1](docs/STAGE1_REPORT.md), [quantization](docs/STAGE2_BLOCK1_REPORT.md), [pruning](docs/STAGE2_BLOCK2_REPORT.md), [weight noise](docs/STAGE2_BLOCK3_REPORT.md), [extension models](docs/STAGE2_BLOCK4_REPORT.md).
