# Stage 2, Block 1 report: random variation and quantization
24 December 2026. The rules were fixed before the run (`DECISIONS.md`, entries 4 and 5). Numbers come from `results/stage2/` (not in git).
This is an interim checkpoint. It is for review only and changes no setting, signal or damage level.

## Answer
- **8 and 6 bits: no change beyond the noise floor**, on any primary endpoint.
- **4 bits: clear harm.** Lesions found fall from 47.6% to 28.7% with the old threshold, and to 15.9% with a recalibrated one.
- **3 bits: the detector no longer works.** With the old threshold it seems to find 42.7% of lesions, but only because it flags 15% of healthy
  brain. With a recalibrated threshold it finds 4.3%.
- **Recalibrating did not rescue either model.** It brought false alarms back to normal, and showed how much detection had been lost.

## What quantization does
A weight normally has millions of possible values. Quantization rounds it to a short list: up to 255 values per channel at 8 bits, 63 at 6 bits,
15 at 4 bits and 7 at 3 bits. "Weight change" below is the size of all rounding errors divided by the size of the weights.

## Random variation: the noise floor
The undamaged model ran three times with different random noise.

| | Seed 0 (Stage 1) | Seed 1 | Seed 2 |
|---|---|---|---|
| Lesions found, seed-0 threshold (policy a) | 47.6% | 49.3% | 48.3% |
| Lesions found, own threshold (policy b) | 47.6% | 48.0% | 49.0% |
| Healthy pixels flagged (policy a) | 1.21% | 1.07% | 1.24% |

**The automatic check passed, narrowly on one part.** The largest difference in lesions found was 1.7 points (limit 5). The largest share of
changed decisions was 14.2% (limit 15%).

**The total is steady, single decisions are not.** Under policy (a), 267 lesions were found in all three runs, 290 in none, and 141 (20%)
depended on the random noise. One lesion changing after damage is therefore not evidence of harm.

Noise floor, now fixed for all three blocks (percentage points):

| Endpoint | Policy | All | Small | Medium | Large |
|---|---|---|---|---|---|
| E1 change in lesions found | a | 1.7 | 2.4 | 3.2 | 14.0 |
| E1 change in lesions found | b | 1.4 | 1.7 | 4.2 | 10.0 |
| E3 lost, or gained | a | 7.4 | 7.4 | 8.4 | 22.0 |
| E3 lost, or gained | b | 7.6 | 7.2 | 8.9 | 20.0 |
| E2 change in healthy pixels flagged | a | 0.17 | | | |

## Quantization results
Changes are damaged minus undamaged, in percentage points, with 95% intervals that resample whole patients. **Bold** = beyond the noise floor.

**Policy (a): keep the undamaged threshold.** Read the last two columns together with the first two.

| Bits | Weight change | Lesions found | Change (E1) | Healthy pixels flagged | Change (E2) |
|---|---|---|---|---|---|
| Undamaged | 0% | 47.6% | | 1.21% | |
| 8 | 1.0% | 47.9% | +0.3 (0.0 to 0.7) | 1.22% | 0.00 (-0.01 to 0.01) |
| 6 | 4.0% | 46.7% | -0.9 (-1.8 to 0.0) | 1.24% | +0.03 (0.01 to 0.05) |
| 4 | 17.9% | 28.7% | **-18.9 (-22.3 to -15.8)** | 3.13% | **+1.92 (1.71 to 2.14)** |
| 3 | 40.8% | 42.7% | -4.9 (-9.8 to 0.1) | 14.71% | **+13.49 (12.50 to 14.63)** |

**Policy (b): recalibrate on 50 healthy scans.**

| Bits | New threshold | Lesions found | Change (E1) | Healthy pixels flagged |
|---|---|---|---|---|
| Undamaged | 0.047 | 47.6% | | 1.21% |
| 8 | 0.047 | 47.7% | +0.1 (-0.3 to 0.7) | 1.21% |
| 6 | 0.047 | 46.3% | -1.3 (-2.4 to -0.4) | 1.22% |
| 4 | 0.072 | 15.9% | **-31.7 (-35.3 to -28.2)** | 1.14% |
| 3 | 0.130 | 4.3% | **-43.3 (-47.0 to -39.4)** | 1.13% |

**By lesion size: share found**

| Bits | Small, a | Medium, a | Large, a | Small, b | Medium, b | Large, b |
|---|---|---|---|---|---|---|
| Undamaged | 34.1% | 75.3% | 66.0% | 34.1% | 75.3% | 66.0% |
| 8 | 34.3% | 75.8% | 66.0% | 34.3% | 75.3% | 66.0% |
| 6 | 33.2% | 74.2% | 66.0% | 33.0% | 73.7% | 64.0% |
| 4 | **22.1%** | **45.8%** | **24.0%** | **12.7%** | **25.3%** | **10.0%** |
| 3 | 38.2% | **53.7%** | **42.0%** | **4.6%** | **4.7%** | **0.0%** |

**Decision flips (E3), all lesions**

| Bits | Lost, a | Gained, a | Lost, b | Gained, b |
|---|---|---|---|---|
| 8 | 0.0 | 0.3 | 0.1 | 0.3 |
| 6 | 1.1 | 0.3 | 1.6 | 0.3 |
| 4 | **21.3** | 2.4 | **32.2** | 0.6 |
| 3 | **23.6** | **18.8** | **44.7** | 1.4 |

## Why 3 bits looks better than 4 bits under policy (a), and is not
Two checks ask how often a "find" would happen without any real detection.

| Bits | Found, a | By chance: another patient's map | Mirror spot, same brain |
|---|---|---|---|
| Undamaged | 47.6% | 14.8% | 5.3% |
| 8 | 47.9% | 14.7% | 5.3% |
| 6 | 46.7% | 14.4% | 5.0% |
| 4 | 28.7% | 14.9% | 12.5% |
| 3 | 42.7% | 69.9% | 72.9% |

At 3 bits the model flags so much that a random spot is "found" more often than a lesion. By the written rule its overall change under policy (a) is
not beyond the noise floor, because the interval just touches 0. That does not mean the model is unharmed: false alarms rose twelvefold.
This is why the plan requires E1 and E2 to be read together.

**A likely reason (looked at after seeing the results, so exploratory).** At 4 and 3 bits the rebuilt healthy brain comes out darker: average brightness
0.65 and 0.60, against 0.74 in the scans and in the undamaged rebuild. Stroke lesions on these scans are darker than the brain around them. A rebuild
that is too dark differs from healthy tissue and resembles a lesion, which would hide lesions. This was not tested directly.

## Checks
- All 4 quantized models and both new undamaged runs finished with status "ok". None failed or met the "collapsed" rule (correlation between input
  and first rebuild on healthy scans: 0.74, 0.74, 0.72 and 0.68 for 8, 6, 4 and 3 bits; limit 0.2). **"Not collapsed" does not mean "works"**: 3 bits shows that.
- Every run used commit `48f4489` and the same config fingerprint, with no uncommitted code. No two runs gave identical maps.
- Separate scoring code gave the same number of lesions found for all 7 models under both policies.
- The endpoint calculation (`src/bmdr/endpoints.py`, `scripts/check_stage2.py`) was written after the run, following the rules in entry 5. The run's own code was not changed.
- The run was stopped once on purpose during seed 1 and relaunched. No scan was skipped or repeated.

## Limits to remember
- **"No change beyond the noise floor" is not proof of no change.** At 6 bits under policy (b) the interval excludes 0 (-2.4 to -0.4), but the change (1.3) is
  smaller than the floor (1.4).
- The noise floor rests on only three runs. Damaged models use the same random noise as the reference, so the floor is a cautious yardstick for them.
- There are only 50 large lesions, so only very large effects can stand out there.
- No p-values are given, and nothing corrects for looking at several models.
- The rounding was simulated on the weights only. This says nothing about speed or memory on real low-bit hardware.
- The slice rule (secondary) started near the floor (11.3%) and supports no conclusion.
- These are quantization results only. Pruning and weight noise come in Blocks 2 and 3. The canary analysis is done once, in Stage 3.
