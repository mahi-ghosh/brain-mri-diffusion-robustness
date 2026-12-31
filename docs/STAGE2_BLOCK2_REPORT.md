# Stage 2, Block 2 report: pruning
24 December 2026. The rules were fixed before the run (`DECISIONS.md`, entries 4 to 6). Numbers come from `results/stage2/` (not in git).
This is an interim checkpoint. It is for review only and changes no setting, signal or damage level.

## Answer
- **10% pruning: a small but real drop.** Lesions found fall from 47.6% to 43.4% with the old threshold and to 44.3% with a recalibrated one. Both drops
  are beyond the noise floor. Healthy false alarms do not change.
- **30% pruning: clear harm.** With the old threshold it flags 17% of healthy brain. With a recalibrated one it finds 14.5% of lesions.
- **50% and 70% pruning: the detector no longer works.** With the old threshold they flag almost half of the healthy brain. With a recalibrated one
  they find 0 and 1 of 698 lesions. 70% also met the "collapsed" rule.
- **Recalibrating did not rescue any of them.** It brought false alarms back to normal, and showed how much detection had been lost.

## What pruning does
Pruning sets the smallest weights of the network to zero, on the idea that small weights matter least. "Weight change" is the size of the removed
weights divided by the size of all the weights.

## Results
Changes are damaged minus undamaged (seed 0), in percentage points, with 95% intervals that resample whole patients. **Bold** = beyond the noise floor
fixed in Block 1.

**Policy (a): keep the undamaged threshold.** A higher number here is **not** better detection; read it with the false alarms beside it.

| Pruned | Weight change | Lesions found | Change (E1) | Healthy pixels flagged | Change (E2) |
|---|---|---|---|---|---|
| Undamaged | 0% | 47.6% | | 1.21% | |
| 10% | 2.1% | 43.4% | **-4.2 (-5.8 to -2.6)** | 1.16% | -0.05 (-0.10 to -0.01) |
| 30% | 11.3% | 63.0% | **+15.5 (12.2 to 18.9)** | 16.94% | **+15.73 (15.20 to 16.22)** |
| 50% | 25.2% | 90.8% | **+43.3 (39.4 to 47.4)** | 45.87% | **+44.66 (44.21 to 45.06)** |
| 70% (collapsed) | 44.1% | 93.7% | **+46.1 (42.4 to 50.1)** | 48.28% | **+47.06 (46.79 to 47.35)** |

**Policy (b): recalibrate on 50 healthy scans.**

| Pruned | New threshold | Lesions found | Change (E1) | Healthy pixels flagged |
|---|---|---|---|---|
| Undamaged | 0.047 | 47.6% | | 1.21% |
| 10% | 0.045 | 44.3% | **-3.3 (-4.8 to -1.8)** | 1.22% |
| 30% | 0.158 | 14.5% | **-33.1 (-36.6 to -29.9)** | 1.19% |
| 50% | 0.457 | 0.0% | **-47.6 (-51.2 to -43.9)** | 1.09% |
| 70% (collapsed) | 0.691 | 0.1% | **-47.4 (-51.0 to -43.7)** | 1.14% |

**By lesion size: share found**

| Pruned | Small, a | Medium, a | Large, a | Small, b | Medium, b | Large, b |
|---|---|---|---|---|---|---|
| Undamaged | 34.1% | 75.3% | 66.0% | 34.1% | 75.3% | 66.0% |
| 10% | **31.2%** | **68.9%** | 58.0% | **31.9%** | **70.5%** | 58.0% |
| 30% | **51.7%** | **87.4%** | 74.0% | **12.0%** | **22.6%** | **6.0%** |
| 50% | **86.0%** | **100%** | **100%** | **0.0%** | **0.0%** | **0.0%** |
| 70% (collapsed) | **90.4%** | **100%** | **100%** | **0.2%** | **0.0%** | **0.0%** |

**Decision flips (E3), all lesions**

| Pruned | Lost, a | Gained, a | Lost, b | Gained, b |
|---|---|---|---|---|
| 10% | 4.6 | 0.4 | 3.7 | 0.4 |
| 30% | 2.3 | **17.8** | **33.2** | 0.1 |
| 50% | 1.1 | **44.4** | **47.6** | 0.0 |
| 70% (collapsed) | 0.1 | **46.3** | **47.6** | 0.1 |

At 10% pruning the flips stay under the noise floor (7.4 and 7.6), yet the change in lesions found is beyond it. Both are true: random flips go both ways and
cancel out, while these go almost all one way (32 lost and 3 gained under policy a).

## Why more pruning seems to "find" more lesions under policy (a), and does not
Two checks ask how often a "find" would happen without any real detection.

| Pruned | Found, a | By chance: another patient's map | Mirror spot, same brain |
|---|---|---|---|
| Undamaged | 47.6% | 14.8% | 5.3% |
| 10% | 43.4% | 13.2% | 4.8% |
| 30% | 63.0% | 57.2% | 48.2% |
| 50% | 90.8% | 93.4% | 93.5% |
| 70% (collapsed) | 93.7% | 94.3% | 92.3% |

At 50% and 70% a lesion is "found" no more often than a random spot, because nearly everything is flagged. Someone who looked only at lesions found, without
the false alarms, would wrongly conclude that pruning improves the detector.

## Side by side with quantization (description only)
| Model | Weight change | Lesions found, b | Change, b |
|---|---|---|---|
| 8 bits | 1.0% | 47.7% | +0.1 |
| **Pruning 10%** | 2.1% | 44.3% | **-3.3** |
| 6 bits | 4.0% | 46.3% | -1.3 |
| Pruning 30% | 11.3% | 14.5% | **-33.1** |
| 4 bits | 17.9% | 15.9% | **-31.7** |
| Pruning 50% | 25.2% | 0.0% | **-47.6** |
| 3 bits | 40.8% | 4.3% | **-43.3** |
| Pruning 70% (collapsed) | 44.1% | 0.1% | **-47.4** |

Detection gets worse as the weights change more, but not only because of that: 10% pruning changes the weights less than 6 bits does and costs more. The kind of
damage seems to matter too. With one model per level this is an observation, not a tested claim.

## Exploratory: rebuilds come out darker
As in Block 1, the more damaged models rebuild healthy brain too dark: average brightness 0.73, 0.67, 0.57 and 0.54 at 10, 30, 50 and 70% pruning, against
0.74 in the scans and the undamaged rebuild. This fits the idea noted in Block 1, that a too-dark rebuild hides dark lesions. It **remains exploratory**: it was
noticed after seeing Block 1's results and has not been tested directly.

## Checks
- The four models ended as ok, collapsed, ok, ok (order 10, 70, 30, 50). None failed. The share of zeroed weights was 10, 30, 50 and 70%, as intended.
- **Collapsed rule:** correlation between scan and first rebuild on 100 healthy scans was 0.74, 0.65, 0.27 and 0.18 for 10, 30, 50 and 70% (limit 0.2). Only 70% is
  below it. **50% is labelled "ok" but finds nothing after recalibration**, so "ok" does not mean "works". The limit stays as fixed.
- Every model used commit `642c1a4` and config fingerprint `ad438e6c870a0e05`, with no uncommitted code. The run was launched once, with no pauses.
- Separate scoring code gave the same number of lesions found for all four models under both policies. All 113 tests pass.
- Recomputing the noise floor and the quantization results gave exactly the Block 1 numbers.

## Limits to remember
- The noise floor rests on only three runs. Damaged models use the same random noise as the reference, so the floor is a cautious yardstick for them.
- For 10% pruning, 43.4% is also below all three undamaged runs under policy (a) (47.6, 49.3 and 48.3%), and 44.3% is below all three under policy (b).
- There are only 50 large lesions. Their 8-point drop at 10% pruning is inside the noise floor, so it may be chance.
- No p-values are given, and nothing corrects for looking at several models.
- The network was not retrained after pruning. In practice people often retrain, which can recover some of the loss; this study does not test that.
- The canary signals were saved but not analysed. That is done once, in Stage 3, after Block 3 (weight noise).
