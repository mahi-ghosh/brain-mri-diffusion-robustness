# Stage 1 report: the undamaged model on real scans
23 December 2026. The plan was fixed before the run (`DECISIONS.md`, entry 3). Numbers come from `results/stage1/` (not in git).

## Answer
**The "too few lesions" rule was not met, so the plan can go ahead.** On the main result the undamaged model found 332 of 698
lesions (47.6%). The limit was 20%. It is a weak detector, though: tiny lesions are almost always missed, and most flagged
pixels are not on a lesion.

## Main result
Brain scaling, brain-oval counting, threshold allowing 1% of healthy pixels to be flagged. A lesion is "found" if at least
10% of its pixels are flagged. Intervals are 95% and resample whole patients.

| Lesion size (pixels at 128x128) | Lesions | Found | 95% interval | Found by chance: another patient's map |
|---|---|---|---|---|
| All | 698 | 47.6% | 43.9-51.2% | 14.8% |
| Small (under 71) | 458 | 34.1% | 29.7-38.7% | 13.3% |
| Medium (71-569) | 190 | 75.3% | 68.9-81.5% | 17.4% |
| Large (570 or more) | 50 | 66.0% | 52.0-78.0% | 18.2% |

## All combinations
| Scaling | Counting | Threshold rule | All | Small | Medium | Large |
|---|---|---|---|---|---|---|
| **Brain** | **Oval** | **1% of pixels** | **47.6%** | **34.1%** | **75.3%** | **66.0%** |
| Brain | Whole image | 1% of pixels | 52.0% | 38.0% | 79.5% | 76.0% |
| Whole slice | Oval | 1% of pixels | 33.0% | 23.4% | 55.8% | 34.0% |
| Whole slice | Whole image | 1% of pixels | 39.0% | 28.8% | 62.6% | 42.0% |
| Brain | Oval | 10% of slices | 11.3% | 5.5% | 24.7% | 14.0% |
| Brain | Whole image | 10% of slices | 6.0% | 2.6% | 14.2% | 6.0% |
| Whole slice | Oval | 10% of slices | 5.7% | 3.7% | 10.0% | 8.0% |
| Whole slice | Whole image | 10% of slices | 2.9% | 1.3% | 6.3% | 4.0% |

Every "10% of slices" row is below the 20% limit overall. That rule is a floor effect.

## False alarms (oval counting)
| Scaling | Rule | Healthy pixels flagged | Healthy slices with any flag | ATLAS non-lesion pixels flagged |
|---|---|---|---|---|
| Brain | 1% of pixels | 1.2% | 100% | 3.5% |
| Brain | 10% of slices | 0.02% | 13% | 0.2% |
| Whole slice | 1% of pixels | 1.3% | 100% | 2.8% |
| Whole slice | 10% of slices | 0.03% | 18% | 0.1% |

Healthy rates come from 100 people not used to set anything. The main 1.2% has an interval of 1.0-1.4%, slightly above target.
ATLAS non-lesion rates are about three times higher, and by scanning site range from 0.2% to 13%.

## Internal threshold
Resetting it on 40 healthy scans moved it from 0.13 to 0.106 for both scalings. At 0.13, 2.4% of healthy pixels were above it.

## Checks
- Separate code gave the same threshold and detection rates. The healthy groups do not overlap. All 86 tests pass.
- **Mirror check (added after seeing the results, `scripts/check_stage1.py`).** The matching spot on the other side of the same
  brain was "found" 5.3% of the time, against 47.3% for the lesions (664 usable lesions; difference 42 points, interval 38-46).
  For large lesions it was 22% against 66%.
- Leaving out the 5 scans (of the 431) with small blank patches in the brain changes 47.6% to 47.8%.

## Limits to remember
- **"Found" is a loose test.** Requiring 25% of the lesion to be flagged gives 34%; requiring 50% gives 15.5%.
- **Only 24% of flagged pixels in the oval are on a lesion.** The rest are mostly scattered over folds and ventricle edges in the
  pictures looked at. Some noisy scans are flagged almost everywhere, so a lesion there can count as found partly by luck.
- **Tiny lesions:** of 105 lesions with 3 pixels or fewer, 2.9% were found, no better than the mirror spot (3.8%).
- **Large lesions were not found more often than medium ones.** There are only 50, so the gap may be chance. In the pictures,
  only parts of large lesions are flagged. One possible reason is that the model rebuilds them as lesion; this was not tested.
- Healthy and lesion scans come from different scanners, so false alarms on healthy people understate those in ATLAS.
- These rates should not be compared directly with the paper's, which reports a different measure (Dice) on a different ATLAS set.
- One random seed was used, so run-to-run variation is not known yet.

## To decide before Stage 2
1. **Slice rule.** Report it but draw no conclusions from it, because there are too few found lesions to lose.
2. **Random variation.** Run the undamaged model with 2 more seeds, so flips caused by damage can be compared with
   flips caused by chance alone.
3. **Internal threshold (0.106).** Keep it fixed for every damaged model, under both policies. Only the final threshold
   would then be recalibrated. Resetting it too would need extra model runs.

**Time:** about 1.8 hours per model for one seed. Twelve damaged models take about 22 hours, plus about 4 hours for the 2 extra seeds.
