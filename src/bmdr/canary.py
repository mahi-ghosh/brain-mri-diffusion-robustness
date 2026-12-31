"""Canary analysis: can a number measured on healthy scans warn that lesion detection has got worse?

Follows docs/DECISIONS.md, entry 4 (part F) and entries 7, 8, 9, 12 and 15. It only reads saved tables. Lesion masks and thresholds are not touched here.

Words used below
  level       one kind and amount of damage. Models at the same level (the three noise 0.3 draws) are averaged into one point. The 12 planned
              models all have different levels, so for them a level is simply a model
  signal      size of a model's average change on the 100 healthy scans, one number per model
  loss        share of lesions found by the undamaged model minus the share found by this model (policy b); the primary target
  change      size of the same difference under policy (a), sign ignored; the secondary target
"""
from dataclasses import dataclass

import numpy as np
from scipy.stats import rankdata

LOSS, CHANGE = "loss_b", "absolute_change_a"
SAME = 1e-12  # levels closer than this differ only by computer rounding. Real differences are far larger (entry 15), so this is not a setting


@dataclass
class Data:
    """Everything the analysis needs. Models, scans and patients are always in the same order."""
    models: list            # names
    kinds: list             # quantization, pruning or noise
    status: list            # ok or collapsed
    above_chance: list      # entry 7: is recalibrated detection above chance?
    level: list             # models with the same label are draws of one level (entry 9)
    signals: list           # names of the five signals
    change: np.ndarray      # healthy scans x models x signals: this model minus undamaged, on the same scan
    lost: dict              # {(policy, size): patients x models}: lesions found by undamaged minus lesions found by this model
    lesions: dict           # {size: patients}: number of lesions

    def only(self, keep):
        """The same data with some models left out."""
        i = np.flatnonzero(keep)
        pick = lambda x: [x[k] for k in i]
        return Data(pick(self.models), pick(self.kinds), pick(self.status), pick(self.above_chance), pick(self.level), self.signals,
                    self.change[:, i], {k: v[:, i] for k, v in self.lost.items()}, self.lesions)


def spearman(x, y):
    """Rank correlation along the last axis; ties share their average rank. Not defined (nan) if either side is all equal."""
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
    usable = np.isfinite(x).all(-1) & np.isfinite(y).all(-1)
    a, b = (rankdata(np.where(usable[..., None], v, 0), axis=-1) for v in (x, y))
    a, b = a - a.mean(-1, keepdims=True), b - b.mean(-1, keepdims=True)
    size = np.sqrt((a ** 2).sum(-1) * (b ** 2).sum(-1))
    return np.divide((a * b).sum(-1), size, out=np.full(size.shape, np.nan), where=size > 1e-9)


def redraws(n, count, seed):
    """How often each of n people is drawn, in `count` resamples of n people with replacement."""
    picks = np.random.default_rng(seed).integers(0, n, (count, n))
    times = np.zeros((count, n))
    np.add.at(times, (np.arange(count)[:, None], picks), 1)
    return times


def signal_values(data, times):
    """resamples x models x signals: size of the average change over the drawn healthy scans."""
    return np.abs(np.tensordot(times, data.change, 1)) / times.sum(1)[:, None, None]


def target_values(data, target, size, times):
    """resamples x models, from the drawn patients."""
    policy = "b_recalibrated" if target == LOSS else "a_keep"
    total = times @ data.lesions[size]
    share = np.divide(times @ data.lost[policy, size], total[:, None], out=np.full((len(times), len(data.models)), np.nan), where=total[:, None] > 0)
    return share if target == LOSS else np.abs(share)


def join_ties(values):
    """Give levels that are equal apart from computer rounding exactly the same number, along axis 1, so that they share a rank.

    Values are sorted; a new group starts wherever the step to the next value is larger than SAME, and every group takes its smallest value.
    Rounding to 12 decimals could still separate two such values that lie on either side of a rounding boundary; this cannot.
    A value without a near-equal neighbour is not changed at all. Missing values (nan) are never joined.
    """
    order = np.argsort(values, axis=1, kind="stable")
    ranked = np.take_along_axis(values, order, 1)
    starts = np.ones(values.shape, bool)
    starts[:, 1:] = ~(np.diff(ranked, axis=1) <= SAME)
    place = np.arange(values.shape[1]).reshape(1, -1, *[1] * (values.ndim - 2))
    first = np.maximum.accumulate(np.where(starts, place, 0), axis=1)
    out = np.empty_like(values)
    np.put_along_axis(out, order, np.take_along_axis(ranked, first, 1), 1)
    return out


def by_level(data, values):
    """Average the models of each level, along axis 1. Each model's own number is worked out first, exactly as in the primary analysis.
    Levels that are truly equal come out exactly equal (entry 15)."""
    names = np.array(data.level)
    return join_ties(np.stack([values[:, names == n].mean(1) for n in dict.fromkeys(data.level)], 1))


def correlations(data, sizes, resamples, seed):
    """One row per target, size and signal: the correlation across levels, with a 95% interval from redrawing people.

    Healthy people and ATLAS patients are redrawn separately; every model uses the same redrawn people.
    """
    scans, patients = len(data.change), len(data.lesions["all"])
    healthy, atlas = redraws(scans, resamples, [seed, 1]), redraws(patients, resamples, [seed, 2])
    real_s, drawn_s = (by_level(data, signal_values(data, t)) for t in (np.ones((1, scans)), healthy))
    rows = []
    for target in (LOSS, CHANGE):
        for size in ("all", *sizes):
            real_t, drawn_t = (by_level(data, target_values(data, target, size, t)) for t in (np.ones((1, patients)), atlas))
            for k, signal in enumerate(data.signals):
                r, drawn = spearman(real_s[0, :, k], real_t[0]).item(), spearman(drawn_s[:, :, k], drawn_t)
                fine = drawn[np.isfinite(drawn)]
                low, high = np.percentile(fine, [2.5, 97.5]) if len(fine) and np.isfinite(r) else (np.nan, np.nan)
                rows.append({"target": target, "size": size, "signal": signal, "models": len(data.models), "levels": real_t.shape[1],
                             "correlation": r, "low": low, "high": high, "resamples_without_a_correlation": int(len(drawn) - len(fine))})
    return rows


def permutation_p(signals, loss, shuffles, seed):
    """One-sided p for each signal. Shuffles which loss belongs to which level; the same shuffles serve every signal."""
    order = np.random.default_rng([seed, 3]).permuted(np.tile(np.arange(len(loss)), (shuffles, 1)), axis=1)
    shuffled, out = np.asarray(loss)[order], []
    for s in np.asarray(signals).T:
        real = spearman(s, loss).item()
        out.append((1 + int((spearman(s, shuffled) >= real - 1e-12).sum())) / (1 + shuffles) if np.isfinite(real) else 1.0)
    return out


def holm(p):
    """Holm correction: smallest p times the number of tests, next times one fewer, and so on, never decreasing, at most 1."""
    p = np.asarray(p, float)
    order, out = np.argsort(p, kind="stable"), np.empty(len(p))
    out[order] = np.minimum(1, np.maximum.accumulate(p[order] * np.arange(len(p), 0, -1)))
    return out.tolist()


def verdicts(data, rows, floor, rules):
    """The written success rule, on the primary target and all lesions only. Returns (rows per signal, conclusion)."""
    signals = by_level(data, signal_values(data, np.ones((1, len(data.change)))))[0]
    loss = by_level(data, target_values(data, LOSS, "all", np.ones((1, len(data.lesions["all"])))))[0]
    kinds = np.array(list(dict(zip(data.level, data.kinds)).values()))
    if len(loss) < rules["min_models"]:
        return [], f"cannot be tested: only {len(loss)} levels"
    if not loss.max() > floor + 1e-12:
        return [], "cannot be tested: the largest loss does not exceed the noise floor"
    main = {r["signal"]: r for r in rows if r["target"] == LOSS and r["size"] == "all"}
    p = permutation_p(signals, loss, rules["permutations"], rules["seed"])
    out = []
    for k, (signal, one, corrected) in enumerate(zip(data.signals, p, holm(p))):
        r = main[signal]
        within = {t: spearman(signals[kinds == t, k], loss[kinds == t]).item() for t in ("quantization", "pruning", "noise")}
        checks = {"strong_enough": r["correlation"] >= rules["min_correlation"] - 1e-12, "interval_above_0": r["low"] > 0,
                  "p_small_enough": corrected < rules["max_p"], "same_direction": sum(w > 0 for w in within.values()) >= 2}
        out.append({"signal": signal, "models": len(data.models), "levels": len(loss), "correlation": r["correlation"], "low": r["low"],
                    "high": r["high"], "p": one, "p_holm": corrected, **{f"within_{t}": w for t, w in within.items()}, **{c: bool(v) for c, v in checks.items()},
                    "succeeds": all(checks.values())})
    good = [r["signal"] for r in out if r["succeeds"]]
    return out, f"{len(good)} of {len(out)} signals succeed" + (": " + ", ".join(good) if good else "")


def analyse(data, floor, sizes, rules):
    """All versions fixed in advance. Returns (correlation rows, verdict rows, {version: conclusion}).

    all_models            the main version; for the 12 planned models this is the primary analysis
    without_collapsed     planned sensitivity analysis (entry 4)
    without_chance_level  exploratory (entry 7): no p-values, no verdict
    The extended set (entry 9) goes through exactly the same steps. Models are left out one by one, before draws are averaged.
    """
    collapsed = np.array([s == "collapsed" for s in data.status])
    table, judged, conclusion = [], [], {}
    for version, keep in (("all_models", ~np.zeros_like(collapsed)), ("without_collapsed", ~collapsed),
                          ("without_chance_level", np.array(data.above_chance, bool))):
        part = data.only(keep)
        if len(set(part.level)) < 3:
            conclusion[version] = f"no correlations: only {len(set(part.level))} levels"
            continue
        rows = correlations(part, sizes, rules["resamples"], rules["seed"])
        table += [{"version": version, **r} for r in rows]
        if version == "without_chance_level":
            conclusion[version] = "exploratory: described only, no verdict"
        elif version == "without_collapsed" and not collapsed.any():
            conclusion[version] = "no model collapsed, so this equals the version with all models"
        else:
            verdict, conclusion[version] = verdicts(part, rows, floor, rules)
            judged += [{"version": version, **r} for r in verdict]
    return table, judged, conclusion


def permutation_p_within(signals, loss, kinds, shuffles, seed):
    """Like permutation_p, but a loss is only ever moved to another level of the same damage type."""
    rng, order = np.random.default_rng([seed, 4]), np.tile(np.arange(len(loss)), (shuffles, 1))
    for kind in dict.fromkeys(kinds):
        i = np.flatnonzero(np.asarray(kinds) == kind)
        order[:, i] = rng.permuted(order[:, i], axis=1)
    shuffled, out = np.asarray(loss)[order], []
    for s in np.asarray(signals).T:
        real = spearman(s, loss).item()
        out.append((1 + int((spearman(s, shuffled) >= real - 1e-12).sum())) / (1 + shuffles) if np.isfinite(real) else 1.0)
    return out


def conservative(data, judged, rules):
    """The two stricter versions of entry 12, on the primary target and all lesions only. Described, never judged.

    judged: the verdict rows of analyse(). Only versions that got p-values there get them here.
    Returns (correlation within each damage type, with intervals; one row per signal with the stricter numbers).
    """
    scans, patients = len(data.change), len(data.lesions["all"])
    healthy, atlas = redraws(scans, rules["resamples"], [rules["seed"], 1]), redraws(patients, rules["resamples"], [rules["seed"], 2])
    collapsed, tested = np.array([s == "collapsed" for s in data.status]), {r["version"] for r in judged}
    within, stricter = [], []
    for version, keep in (("all_models", ~np.zeros_like(collapsed)), ("without_collapsed", ~collapsed),
                          ("without_chance_level", np.array(data.above_chance, bool))):
        if version == "without_collapsed" and not collapsed.any():
            continue
        part = data.only(keep)
        real_s, drawn_s = (by_level(part, signal_values(part, t)) for t in (np.ones((1, scans)), healthy))
        real_t, drawn_t = (by_level(part, target_values(part, LOSS, "all", t)) for t in (np.ones((1, patients)), atlas))
        kinds, positive = np.array(list(dict(zip(part.level, part.kinds)).values())), {s: 0 for s in data.signals}
        for k, signal in enumerate(data.signals):
            for kind in ("quantization", "pruning", "noise"):
                i, r, low, high, left_out = np.flatnonzero(kinds == kind), np.nan, np.nan, np.nan, len(healthy)
                if len(i) >= 3:  # with two levels a rank correlation can only be -1 or 1
                    r, drawn = spearman(real_s[0, i, k], real_t[0, i]).item(), spearman(drawn_s[:, i, k], drawn_t[:, i])
                    fine = drawn[np.isfinite(drawn)]
                    left_out = len(drawn) - len(fine)
                    if len(fine) and np.isfinite(r):
                        low, high = np.percentile(fine, [2.5, 97.5])
                positive[signal] += r > 0
                within.append({"version": version, "signal": signal, "damage": kind, "levels": len(i), "correlation": r, "low": low, "high": high,
                               "resamples_without_a_correlation": int(left_out)})
        if version in tested:
            p = permutation_p_within(real_s[0], real_t[0], kinds, rules["permutations"], rules["seed"])
            stricter += [{"version": version, "signal": s, "levels": len(kinds), "types_positive": int(positive[s]), "all_three_types_positive": bool(positive[s] == 3),
                          "p_shuffled_within_type": one, "p_shuffled_within_type_holm": corrected} for s, one, corrected in zip(data.signals, p, holm(p))]
    return within, stricter
