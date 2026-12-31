# Stage 2, Block 4 report: extra models (EXTENSION)
26 December 2026. **These 10 models are an extension, not part of the original plan.** The midpoint levels were listed after Blocks 1 and 2 were seen, and the two
extra noise draws were chosen after Block 3 (`DECISIONS.md`, entries 7 and 8). The rules are the same as before. Numbers come from `results/stage2/` (not in git).
This checkpoint changes no setting, signal or damage level.

## Answer
- **Quantization: 7 and 5 bits show no change beyond the noise floor.** The sharp drop lies between 5 bits (48.0% found) and 4 bits (15.9%).
- **Pruning gets worse early and then fails.** After recalibration, 20% pruning finds 38.7% of lesions, 30% finds 14.5%, and 40% and 60% find almost nothing.
- **Weight noise: 0.017 and 0.055 show no change.** Noise 0.17 raises lesions found and false alarms slightly under the old threshold; recalibrating removes both.
- **The three draws at noise 0.3 agree in direction but not in size.** After recalibration they lose 3.4, 7.4 and 4.4 points.

## Results
Changes are damaged minus undamaged (seed 0), in percentage points, with 95% intervals that resample whole patients. **Bold** = beyond the noise floor
fixed in Block 1.

**Policy (a): keep the undamaged threshold.** A higher number is **not** automatically better detection; read it with the false alarms beside it.

| Model | Weight change | Lesions found | Change (E1) | Healthy pixels flagged | Change (E2) |
|---|---|---|---|---|---|
| Undamaged | 0% | 47.6% | | 1.21% | |
| 7 bits | 2.0% | 47.1% | -0.4 (-1.2 to 0.1) | 1.21% | -0.01 (-0.02 to 0.01) |
| 5 bits | 8.4% | 48.0% | +0.4 (-0.6 to 1.4) | 1.18% | -0.03 (-0.06 to 0.00) |
| Pruning 20% | 6.1% | 54.0% | **+6.4 (4.4 to 8.6)** | 3.49% | **+2.28 (2.09 to 2.47)** |
| Pruning 40% | 17.7% | 80.8% | **+33.2 (28.9 to 37.9)** | 42.47% | **+41.25 (40.60 to 41.89)** |
| Pruning 60% | 33.9% | 92.8% | **+45.3 (41.5 to 49.1)** | 48.45% | **+47.24 (46.94 to 47.52)** |
| Noise 0.017 | 1.7% | 48.1% | +0.6 (0.0 to 1.3) | 1.21% | -0.01 (-0.02 to 0.01) |
| Noise 0.055 | 5.5% | 48.3% | +0.7 (-0.3 to 1.7) | 1.21% | 0.00 (-0.03 to 0.03) |
| Noise 0.17 | 17.0% | 49.9% | **+2.3 (0.7 to 4.0)** | 1.51% | **+0.30 (0.22 to 0.38)** |
| Noise 0.3, draw 1 | 30.0% | 53.4% | **+5.9 (3.5 to 8.3)** | 2.95% | **+1.74 (1.55 to 1.93)** |
| Noise 0.3, draw 2 | 30.0% | 52.4% | **+4.9 (2.9 to 6.9)** | 2.61% | **+1.40 (1.22 to 1.58)** |

**Policy (b): recalibrate on 50 healthy scans.**

| Model | New threshold | Lesions found | Change (E1) | Healthy pixels flagged |
|---|---|---|---|---|
| Undamaged | 0.047 | 47.6% | | 1.21% |
| 7 bits | 0.046 | 47.3% | -0.3 (-0.9 to 0.2) | 1.22% |
| 5 bits | 0.046 | 48.0% | +0.4 (-0.6 to 1.4) | 1.19% |
| Pruning 20% | 0.070 | 38.7% | **-8.9 (-11.2 to -6.7)** | 1.35% |
| Pruning 40% | 0.308 | 0.3% (2 lesions) | **-47.3 (-50.9 to -43.6)** | 1.11% |
| Pruning 60% | 0.670 | 0.0% | **-47.6 (-51.2 to -43.9)** | 1.11% |
| Noise 0.017 | 0.047 | 48.1% | +0.6 (0.0 to 1.3) | 1.21% |
| Noise 0.055 | 0.047 | 48.3% | +0.7 (-0.3 to 1.7) | 1.21% |
| Noise 0.17 | 0.051 | 48.0% | +0.4 (-1.4 to 2.3) | 1.24% |
| Noise 0.3, draw 1 | 0.066 | 40.1% | **-7.4 (-9.9 to -5.1)** | 1.34% |
| Noise 0.3, draw 2 | 0.064 | 43.1% | **-4.4 (-6.5 to -2.3)** | 1.29% |

**By lesion size: share found** (only models with a change beyond the floor)

| Model | Small, a | Medium, a | Large, a | Small, b | Medium, b | Large, b |
|---|---|---|---|---|---|---|
| Undamaged | 34.1% | 75.3% | 66.0% | 34.1% | 75.3% | 66.0% |
| Pruning 20% | **41.7%** | **80.0%** | 68.0% | **28.8%** | **63.7%** | **34.0%** |
| Pruning 40% | **72.9%** | **96.8%** | **92.0%** | **0.2%** | **0.5%** | **0.0%** |
| Pruning 60% | **89.1%** | **100.0%** | **100.0%** | **0.0%** | **0.0%** | **0.0%** |
| Noise 0.17 | 35.6% | 77.9% | 74.0% | 34.3% | 76.3% | 66.0% |
| Noise 0.3, draw 1 | **40.2%** | 78.4% | 80.0% | **28.4%** | **64.7%** | 54.0% |
| Noise 0.3, draw 2 | **38.4%** | 77.9% | **84.0%** | **29.3%** | 71.1% | 64.0% |

**Decision flips (E3), all lesions**

| Model | Lost, a | Gained, a | Lost, b | Gained, b |
|---|---|---|---|---|
| 7 bits | 0.6 | 0.1 | 0.4 | 0.1 |
| 5 bits | 0.7 | 1.1 | 0.7 | 1.1 |
| Pruning 20% | 1.3 | **7.7** | **9.9** | 1.0 |
| Pruning 40% | 5.0 | **38.3** | **47.3** | 0.0 |
| Pruning 60% | 0.3 | **45.6** | **47.6** | 0.0 |
| Noise 0.017 | 0.1 | 0.7 | 0.1 | 0.7 |
| Noise 0.055 | 0.6 | 1.3 | 0.6 | 1.3 |
| Noise 0.17 | 1.3 | 3.6 | 2.6 | 3.0 |
| Noise 0.3, draw 1 | 2.1 | **8.0** | **9.5** | 2.0 |
| Noise 0.3, draw 2 | 1.3 | 6.2 | 6.6 | 2.1 |

## How much does one random draw matter? (noise 0.3)
| Draw | Found, a | Healthy flagged, a | Found, b | Change, b |
|---|---|---|---|---|
| 0 (Block 3) | 56.0% | 3.13% | 44.1% | **-3.4** |
| 1 | 53.4% | 2.95% | 40.1% | **-7.4** |
| 2 | 52.4% | 2.61% | 43.1% | **-4.4** |
| Average | 54.0% | 2.90% | 42.5% | -5.1 |

- All three draws tell the same story: more finds and more false alarms with the old threshold, fewer finds after recalibration.
- **The size differs by up to 4 points between draws, so one draw is not enough to state how much noise 0.3 costs.** Draw 0, the only one in Block 3, was the mildest.
- After recalibration, 250 of 698 lesions are found by all three draws and 360 by none. Two draws disagree on 7% to 9% of lesions. Two undamaged runs
  with different sampling seeds disagree on 13% to 14%. The three draws share one sampling seed, so this is the effect of the draw alone.
- The other noise levels still have one draw each. Three draws give a rough idea of the spread, not a precise one.

## Are the "finds" real?
| Model | Found, a | By chance: another patient's map | Mirror spot, same brain | Found, b | By chance, b |
|---|---|---|---|---|---|
| Undamaged | 47.6% | 14.8% | 5.3% | 47.6% | 14.8% |
| Pruning 20% | 54.0% | 23.8% | 13.6% | 38.7% | 13.7% |
| Pruning 40% | 80.8% | 90.0% | 91.4% | 0.3% | 4.2% |
| Pruning 60% | 92.8% | 94.3% | 93.5% | 0.0% | 2.8% |
| Noise 0.17 | 49.9% | 15.1% | 4.5% | 48.0% | 13.9% |
| Noise 0.3, draw 1 | 53.4% | 19.7% | 11.1% | 40.1% | 12.6% |
| Noise 0.3, draw 2 | 52.4% | 19.0% | 7.1% | 43.1% | 13.1% |

**At 40% and 60% pruning the high numbers under policy (a) mean nothing.** Nearly half of the healthy brain is flagged, and a random patient's map "finds" as many
lesions or more. After recalibration both are at or below chance.

## The planned and extra levels together (description only)
Lesions found after recalibration. Extra models are in *italics*.

| Quantization | | Pruning | | Weight noise | |
|---|---|---|---|---|---|
| 8 bits | 47.7% | 10% | 44.3% | 0.01 | 47.7% |
| *7 bits* | *47.3%* | *20%* | *38.7%* | *0.017* | *48.1%* |
| 6 bits | 46.3% | 30% | 14.5% | 0.03 | 48.1% |
| *5 bits* | *48.0%* | *40%* | *0.3%* | *0.055* | *48.3%* |
| 4 bits | 15.9% | 50% | 0.0% | 0.1 | 48.9% |
| 3 bits | 4.3% | *60%* | *0.0%* | *0.17* | *48.0%* |
| | | 70% (collapsed) | 0.1% | 0.3 (*3 draws*) | 44.1%, *40.1%*, *43.1%* |

The extra levels support the Block 3 observation that **the size of the weight change does not predict the harm by itself**. Noise 0.17 and 40% pruning change the
weights by almost the same amount (17.0% and 17.7%). One keeps its detection after recalibration; the other loses all of it.

**Correction to the size of one Block 3 statement.** That report said noise 0.3 costs about a tenth as much detection as 4 bits or 30% pruning. That was draw 0.
Over the three draws it is about a tenth to a quarter.

## Exploratory: brightness of the rebuilds
Average brightness of the rebuilt healthy brain is 0.743 for the undamaged model. It is 0.74 to 0.75 for 7 and 5 bits and the three lower noise levels, and 0.743, 0.735
and 0.749 for the three noise 0.3 draws. Pruning gets darker step by step: 0.723 (20%), 0.666 (30%), 0.589 (40%), 0.540 (60%). Noise 0.3 again loses detection without
clear darkening. The idea **remains exploratory**.

## Checks
- All 10 models ended "ok", in the planned order. None failed or collapsed. The run was launched once, with no pauses or warnings; the hottest batch was 80 °C.
- **60% pruning is "not collapsed" by a hair:** its correlation between scan and first rebuild is 0.2008 and the limit is 0.2. The rule is not changed. It finds no
  lesions after recalibration, like the collapsed 70% model.
- Every model used commit `ca9cbbd` and config fingerprint `ad438e6c870a0e05`, with no uncommitted code. The damage reached the intended level in each.
- Separate scoring code gave the same number of lesions found for all 10 models under both policies.
- Recomputing the noise floor and all 300 earlier endpoint rows gave exactly the earlier numbers.
- **A game emulator was used on the PC during the run**, seen open at 00:24 and 00:35 on 26 December, while 40% pruning was running. At 00:35 it used only the Intel
  graphics chip; at 00:24 this was not checked. There was no error, and batch times stayed in the usual range. Sharing a GPU normally changes speed, not numbers. The
  batches were not recalculated to prove it. When the emulator was closed is not known.
- For the exploratory canary version without models at chance level (entry 7), 40% and 60% pruning would be left out of the extended set, besides 3 bits and 50% and 70%.

## Limits to remember
- **This is an extension.** The extra levels sit where earlier blocks had left gaps, and the results of those blocks were known when they were listed.
- Neighbouring levels are not independent, and all levels except noise 0.3 have one model each.
- "Not beyond the noise floor" means no change was shown. It does not prove there is none. The floor rests on only three runs.
- There are only 50 large lesions, so their changes are uncertain. No p-values are given, and nothing corrects for looking at many models.
- **No canary analysis has been run.** The canary signals were saved, and their values were not looked at for these 10 models.
