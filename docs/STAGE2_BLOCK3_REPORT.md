# Stage 2, Block 3 report: weight noise
25 December 2026. The rules were fixed before the run (`DECISIONS.md`, entries 4 to 7). Numbers come from `results/stage2/` (not in git).
This is an interim checkpoint. It is for review only and changes no setting, signal or damage level.

## Answer
- **Noise 0.01, 0.03 and 0.1: no change beyond the noise floor** in lesions found, false alarms or decision flips, under either policy.
- **Noise 0.3: a real but moderate change.** With the old threshold it finds more lesions (56.0% against 47.6%), but it also flags 2.6 times as much
  healthy brain (3.13% against 1.21%). With a recalibrated threshold it finds slightly fewer (44.1%).
- **Recalibrating worked much better here than for the heavy damage in Blocks 1 and 2.** False alarms came back near normal and most detection was kept.
- **Each level is one random draw.** These results describe four particular noisy models, not weight noise in general.

## What weight noise does
It adds a small random number to every weight. The level is the typical size of that number, as a share of the spread (standard deviation, "std") of the
weights in the same tensor (one block of weights). All four levels use the same random draw at four sizes.

## Results
Changes are damaged minus undamaged (seed 0), in percentage points, with 95% intervals that resample whole patients. **Bold** = beyond the noise floor
fixed in Block 1.

**Policy (a): keep the undamaged threshold.** A higher number here is **not** automatically better detection; read it with the false alarms beside it.

| Noise | Weight change | Lesions found | Change (E1) | Healthy pixels flagged | Change (E2) |
|---|---|---|---|---|---|
| Undamaged | 0% | 47.6% | | 1.21% | |
| 0.01 | 1.0% | 47.7% | +0.1 (-0.3 to 0.7) | 1.21% | 0.00 (-0.01 to 0.01) |
| 0.03 | 3.0% | 48.1% | +0.6 (-0.1 to 1.4) | 1.21% | -0.01 (-0.03 to 0.01) |
| 0.1 | 10.0% | 49.3% | +1.7 (0.6 to 3.0) | 1.26% | +0.04 (0.00 to 0.09) |
| 0.3 | 30.0% | 56.0% | **+8.5 (6.2 to 10.8)** | 3.13% | **+1.92 (1.70 to 2.13)** |

**Noise 0.1 under policy (a) is a borderline case.** Its interval excludes 0, but the change is 12 lesions of 698, exactly the size of the noise floor. The rule
says "exceeds", so it does not count. Its 49.3% also equals the best undamaged run (seed 1).

**Policy (b): recalibrate on 50 healthy scans.**

| Noise | New threshold | Lesions found | Change (E1) | Healthy pixels flagged |
|---|---|---|---|---|
| Undamaged | 0.047 | 47.6% | | 1.21% |
| 0.01 | 0.047 | 47.7% | +0.1 (-0.3 to 0.7) | 1.21% |
| 0.03 | 0.046 | 48.1% | +0.6 (-0.1 to 1.4) | 1.21% |
| 0.1 | 0.047 | 48.9% | +1.3 (-0.1 to 2.7) | 1.21% |
| 0.3 | 0.069 | 44.1% | **-3.4 (-5.5 to -1.1)** | 1.32% |

**By lesion size: share found**

| Noise | Small, a | Medium, a | Large, a | Small, b | Medium, b | Large, b |
|---|---|---|---|---|---|---|
| Undamaged | 34.1% | 75.3% | 66.0% | 34.1% | 75.3% | 66.0% |
| 0.01 | 34.1% | 75.3% | 68.0% | 34.1% | 75.3% | 68.0% |
| 0.03 | 34.7% | 75.3% | 68.0% | 34.7% | 75.3% | 68.0% |
| 0.1 | 35.4% | 76.8% | 72.0% | 35.4% | 76.3% | 68.0% |
| 0.3 | **42.1%** | **83.7%** | 78.0% | **30.3%** | 73.7% | 58.0% |

At noise 0.3 with a recalibrated threshold, only the drop for small lesions is beyond the noise floor.

**Decision flips (E3), all lesions**

| Noise | Lost, a | Gained, a | Lost, b | Gained, b |
|---|---|---|---|---|
| 0.01 | 0.1 | 0.3 | 0.1 | 0.3 |
| 0.03 | 0.3 | 0.9 | 0.3 | 0.9 |
| 0.1 | 0.4 | 2.1 | 0.9 | 2.1 |
| 0.3 | 1.0 | **9.5** | 5.7 | 2.3 |

At noise 0.3 after recalibration the flips stay under the noise floor (7.6), yet the change in lesions found is beyond it. As with 10% pruning, the flips go
mostly one way (40 lesions lost, 16 gained), so they do not cancel out.

## Is noise 0.3 "better" with the old threshold?
Two checks ask how often a "find" would happen without any real detection.

| Noise | Found, a | By chance: another patient's map | Mirror spot, same brain |
|---|---|---|---|
| Undamaged | 47.6% | 14.8% | 5.3% |
| 0.01 | 47.7% | 14.7% | 5.0% |
| 0.03 | 48.1% | 14.5% | 4.5% |
| 0.1 | 49.3% | 14.5% | 4.2% |
| 0.3 | 56.0% | 20.0% | 6.2% |

This is not like heavy pruning, where nearly everything was flagged and "finds" matched chance. Here the finds stay far above chance. But part of the gain is
bought with extra false alarms: once these are brought back near the usual level, the model finds slightly **fewer** lesions than the undamaged one. So
noise did not improve the detector.

## All 12 damaged models side by side (description only)
| Model | Weight change | Lesions found, b | Change, b |
|---|---|---|---|
| 8 bits | 1.0% | 47.7% | +0.1 |
| Noise 0.01 | 1.0% | 47.7% | +0.1 |
| **Pruning 10%** | 2.1% | 44.3% | **-3.3** |
| Noise 0.03 | 3.0% | 48.1% | +0.6 |
| 6 bits | 4.0% | 46.3% | -1.3 |
| Noise 0.1 | 10.0% | 48.9% | +1.3 |
| Pruning 30% | 11.3% | 14.5% | **-33.1** |
| 4 bits | 17.9% | 15.9% | **-31.7** |
| Pruning 50% | 25.2% | 0.0% | **-47.6** |
| Noise 0.3 | 30.0% | 44.1% | **-3.4** |
| 3 bits | 40.8% | 4.3% | **-43.3** |
| Pruning 70% (collapsed) | 44.1% | 0.1% | **-47.4** |

**The size of the weight change does not predict the harm by itself.** Noise 0.3 changes the weights more than 4 bits or 30% pruning, yet costs about a tenth as much
detection. The kind of damage seems to matter a lot. One possible reason is that random noise pushes weights both ways and partly averages out, while
pruning and coarse rounding change them in a systematic way. This study did not test that reason, and there is one model per level.

## Exploratory: rebuilds do not come out darker
Average brightness of the rebuilt healthy brain is 0.743 at all four noise levels, the same as undamaged (0.743; the scans are 0.740). The five models that lost
most or all of their detection in Blocks 1 and 2 were darker (0.54 to 0.67). Noise 0.3 lost a little detection without any darkening, so darkening cannot explain
every loss. The idea **remains exploratory**.

## Checks
- All four models ended "ok" (order 0.01, 0.3, 0.03, 0.1). None failed or collapsed. The measured noise was 0.010, 0.030, 0.100 and 0.300 of the std, as intended.
- Correlation between scan and first rebuild on 100 healthy scans was 0.74, 0.74, 0.74 and 0.73 (collapsed limit 0.2).
- Every model used commit `91da845` and config fingerprint `ad438e6c870a0e05`, with no uncommitted code. The run was launched once, with no pauses.
- Separate scoring code gave the same number of lesions found for all four models under both policies. All 113 tests pass.
- Recomputing the noise floor and the quantization and pruning results gave exactly the earlier numbers.
- For the second exploratory canary analysis (entry 7), all four noise models are above chance after recalibration, so all four stay in. The models left out
  are 3 bits and 50% and 70% pruning.

## Limits to remember
- **One random draw per level.** Another draw could do more or less harm, most of all at 0.3. Because the four levels share one draw, they are not four
  independent tests either.
- The noise floor rests on only three runs. Damaged models use the same random sampling noise as the reference, so the floor is a cautious yardstick for them.
- "Not beyond the noise floor" means no change was shown. It does not prove there is none.
- At noise 0.3, healthy pixels flagged after recalibration are 1.32% on the test scans, slightly above the 1% target, as for the undamaged model (1.21%).
- There are only 50 large lesions, so their changes are uncertain.
- No p-values are given, and nothing corrects for looking at several models.
- The canary signals were saved but not analysed. That is done once, in Stage 3, after approval.
