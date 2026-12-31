"""Draw the Stage 3 figures from the saved results. Reads the results folder only; runs no model and no canary analysis. About 20 seconds, CPU.

    python scripts/make_figures.py                                 results/rerun/
    python scripts/make_figures.py --results results/original      the original study
    python scripts/make_figures.py --new-only                      Figures 7 to 15 only; the files of Figures 1 to 6 stay as they are

Writes to stage3/figures/ in the results folder: one PNG and one CSV of the plotted numbers per figure, a CSV table of all models, and overview.html
(everything on one page, pictures included). Each CSV row names the file its numbers come from. No existing result file is changed.

The numbers in titles and captions are taken from the same results as the plotted points. A finding is stated only if those results show it.
"""
import argparse
import base64
import html
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from scipy.ndimage import gaussian_filter  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT, RESULTS, add_results_option, load_config  # noqa: E402
from bmdr.stage2 import model_name, substages  # noqa: E402
from bmdr.synthetic import make_slice  # noqa: E402

STAGE2, STAGE3 = RESULTS / "stage2", RESULTS / "stage3"
MAIN = {"counting": "brain_oval", "rule": "voxel_fpr"}  # the main result: oval counting, 1% pixel rule
A, B = "a_keep", "b_recalibrated"
POLICY = {A: "Policy (a): keep the undamaged threshold", B: "Policy (b): recalibrate on healthy scans"}
KINDS = {"quantization": "Quantization", "pruning": "Pruning", "noise": "Weight noise"}
AXIS = {"quantization": "Bits per weight", "pruning": "Weights set to zero (%)", "noise": "Noise (share of weight spread)"}
COLOUR = {"quantization": "#2a78d6", "pruning": "#eb6834", "noise": "#1baf7a"}
SIZES = {"small": "#6aabf1", "medium": "#2370cd", "large": "#0e3d7e"}
SIGNALS = {"recon_error": "Reconstruction error", "q99": "99th percentile score", "q999": "99.9th percentile score",
           "flagged_share": "Share flagged", "mask_share": "Internal mask area"}
INK, SOFT, GRID, BAND = "#191919", "#666666", "#e6e6e6", "#e9e9e9"
SCHEMATIC = "schematic, synthetic slice, not a patient scan"

plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10, "text.color": INK, "axes.labelcolor": SOFT, "axes.edgecolor": "#bdbdbd",
                     "xtick.color": SOFT, "ytick.color": SOFT, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
                     "grid.color": GRID, "grid.linewidth": 0.8, "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left"})


# ---- numbers -------------------------------------------------------------------------------------------------------------------

def label(kind, level, draw=0):
    if kind == "none":
        return "Undamaged"
    text = {"quantization": f"{level:g} bits", "pruning": f"Pruning {level:g}%", "noise": f"Noise {level:g}"}[kind]
    return text + (f", draw {draw}" if kind == "noise" and level == 0.3 else "")


def planned_names(cfg):
    return {model_name(*r) for runs in substages(cfg).values() for r in runs if r[0] != "none"}


def load_models(folder, planned):
    """One row per model and lesion size: share found, false alarms, flips and changes, all in percent, copied from the saved tables."""
    ends = pd.read_csv(folder / "endpoints.csv")
    rows = []
    for name in ["undamaged_seed0", *ends["model"].unique()]:
        s = pd.read_csv(folder / name / "summary_lesions.csv")
        s = s[(s["overlap"] == 0.1) & (s["counting"] == MAIN["counting"]) & (s["rule"] == MAIN["rule"])]
        f = pd.read_csv(folder / name / "summary_false_alarms.csv")
        f = f[(f["cohort"] == "healthy_test") & (f["counting"] == MAIN["counting"]) & (f["rule"] == MAIN["rule"])].set_index("policy")["pixels_flagged"]
        mine = ends[ends["model"] == name].set_index(["endpoint", "policy", "size", "what"])
        for size, g in s.groupby("size", sort=False):
            g = g.set_index("policy")
            kind, level, draw = g["damage"].iloc[0], g["level"].iloc[0], g["damage_seed"].iloc[0]
            row = {"model": name, "label": label(kind, level, draw), "damage": kind, "level": level, "draw": draw, "size": size,
                   "set": "reference" if kind == "none" else "planned" if name in planned else "extension", "lesions": g["lesions"].iloc[0]}
            row |= {f"found_{s}_{end}": 100 * g.loc[p, f"found_{end}"] for p, s in ((A, "a"), (B, "b")) for end in ("low", "high")}
            for p, short in ((A, "a"), (B, "b")):
                row |= {f"found_{short}": 100 * g.loc[p, "found"], f"healthy_flagged_{short}": 100 * f[p]}
                if kind == "none":
                    continue
                e1 = mine.loc[("E1", p, size, "change in lesions found")]
                row |= {f"change_{short}": 100 * e1["value"], f"change_{short}_low": 100 * e1["low"], f"change_{short}_high": 100 * e1["high"],
                        f"floor_{short}": 100 * e1["floor"], f"beyond_floor_{short}": bool(e1["beyond"])}
                for what in ("lost", "gained"):
                    e3 = mine.loc[("E3", p, size, what)]
                    row |= {f"{what}_{short}": 100 * e3["value"], f"{what}_{short}_beyond_floor": bool(e3["beyond"])}
                if p == A and size == "all":
                    e2 = mine.loc[("E2", p, size, "change in healthy pixels flagged")]
                    row |= {"change_healthy_a": 100 * e2["value"], "change_healthy_a_low": 100 * e2["low"], "change_healthy_a_high": 100 * e2["high"],
                            "change_healthy_a_beyond_floor": bool(e2["beyond"])}
            if kind != "none":
                row |= {"weight_change": 100 * mine["relative_change"].iloc[0], "status": mine["status"].iloc[0]}
            rows.append(row)
    t = pd.DataFrame(rows)
    order = {"none": 0, "quantization": 1, "pruning": 2, "noise": 3}
    key = t["level"].where(t["damage"] != "quantization", -t["level"])  # mildest damage first
    return t.assign(_k=t["damage"].map(order), _l=key).sort_values(["_k", "_l", "draw"], kind="stable").drop(columns=["_k", "_l"]).reset_index(drop=True)


def places(models):
    """Horizontal place of each model: levels evenly spaced, mildest damage left, the draws of one level side by side."""
    x = {}
    for _, g in models[(models["size"] == "all") & (models["damage"] != "none")].groupby("damage", sort=False):
        for i, (_, level) in enumerate(g.groupby("level", sort=False)):
            for j, name in enumerate(level["model"]):
                x[name] = i + 0.22 * (j - (len(level) - 1) / 2)
    return x


def spearman(x, y):
    """Rank correlation with averaged ranks for ties, where values within 1e-12 count as equal, as in the canary analysis."""
    def rank(v):
        v = np.asarray(v, dtype=float)
        order = np.argsort(v, kind="stable")
        s = v[order]
        group = np.concatenate([[0], np.cumsum(np.diff(s) > 1e-12)])
        r = np.empty(len(v))
        r[order] = [np.flatnonzero(group == g).mean() for g in group]
        return r
    return float(np.corrcoef(rank(x), rank(y))[0, 1])


# ---- drawing helpers -----------------------------------------------------------------------------------------------------------

def marker(ax, x, y, colour, kind, size=52, shape="o"):
    """Filled = planned, hollow = extension, grey centre = average of planned and extension draws."""
    face = {"planned": colour, "extension": "white", "mixed": "#c9c9c9"}[kind]
    ax.scatter([x], [y], s=size, marker=shape, facecolor=face, edgecolor=colour if kind != "planned" else "white", linewidth=1.8 if kind != "planned" else 0.6, zorder=4)


def level_axis(ax, models, x, kind):
    g = models[(models["size"] == "all") & (models["damage"] == kind)]
    levels = list(dict.fromkeys(g["level"]))
    ax.set_xticks(range(len(levels)), [f"{v:g}" for v in levels])
    ax.set_xlim(-0.6, len(levels) - 0.4)
    ax.grid(axis="x", visible=False)
    return g.assign(x=g["model"].map(x))


def finish(fig, name, table, source, out):
    table = table.assign(source=source) if "source" not in table else table
    table["source"] = table["source"].map(where)
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / f"{name}.png", dpi=160, facecolor="white")
    plt.close(fig)
    table.to_csv(out / f"{name}.csv", index=False)


def set_key(models):
    n = models[models["size"] == "all"]["set"].value_counts()
    key = [Line2D([], [], marker="o", ls="", mfc=SOFT, mec="white", ms=8, label=f"In the original plan ({n.get('planned', 0)} models)")]
    if n.get("extension", 0):
        key.append(Line2D([], [], marker="o", ls="", mfc="white", mec=SOFT, mew=1.8, ms=7, label=f"Extension, added after Blocks 1 to 3 ({n['extension']} models)"))
    return key


def where(text):
    """The file names in a source note, with the results folder that was read."""
    folder = STAGE2.parent
    name = folder.relative_to(REPO_ROOT).as_posix() if folder.is_relative_to(REPO_ROOT) else folder.as_posix()
    return text.replace("results/", name + "/")


def limits(usual, low, high):
    """The usual axis range, made larger if a result falls outside it."""
    room = 0.03 * (usual[1] - usual[0])
    return min(usual[0], np.nanmin(low) - room), max(usual[1], np.nanmax(high) + room)


ENDS = "results/stage2/endpoints.csv; results/stage2/<model>/summary_lesions.csv; results/stage2/<model>/summary_false_alarms.csv"


# ---- what the results show ----------------------------------------------------------------------------------------------------

def everything(models):
    return models[(models["size"] == "all") & (models["damage"] != "none")]


def join(words):
    words = list(words)
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)


def level_list(models, chosen):
    """The chosen models in words, such as '4 and 3 bits; every pruning level; noise 0.3 (3 of 3 draws)'."""
    parts = []
    for kind, g in models.assign(chosen=chosen).groupby("damage", sort=False):
        hits = [(level, int(d["chosen"].sum()), len(d)) for level, d in g.groupby("level", sort=False)]
        some = [f"{level:g}" + ("%" if kind == "pruning" else "") + (f" ({n} of {total} draws)" if total > 1 else "") for level, n, total in hits if n]
        if some and all(n == total for _, n, total in hits):
            parts.append(f"every {KINDS[kind].lower()} level")
        elif some:
            parts.append(join(some) + " bits" if kind == "quantization" else f"{kind} {join(some)}")
    return "; ".join(parts)


def false_finds(models):
    """50% pruning with the old threshold, and whether its extra finds are false: more found, far more healthy brain flagged, fewer found once recalibrated."""
    g = models[models["size"] == "all"].set_index("model")
    if "pruning_50" not in g.index:
        return None, False
    m, start = g.loc["pruning_50"], g.loc["undamaged_seed0", "healthy_flagged_a"]
    return m, bool(m["beyond_floor_a"] and m["change_a"] > 0 and m["change_healthy_a_beyond_floor"] and m["healthy_flagged_a"] > 5 * start
                   and m["beyond_floor_b"] and m["change_b"] < 0)


def matched_pair(models):
    """Two models of different damage kinds with nearly the same weight change (within 1 point): one within the noise floor, one that lost over 10 points
    more. The pair with the largest gap, or None."""
    g = [m for _, m in everything(models).iterrows()]
    pairs = [(b["change_b"] - a["change_b"], b, a) for b in g for a in g if a["damage"] != b["damage"] and abs(a["weight_change"] - b["weight_change"]) <= 1
             and not b["beyond_floor_b"] and a["beyond_floor_b"] and b["change_b"] - a["change_b"] > 10]
    return max(pairs, key=lambda x: x[0])[1:] if pairs else None


def is_reproduction(folder):
    """The original study's results do not carry this label."""
    return json.loads((folder / "canary_primary" / "summary.json").read_text())["analysis"].startswith("reproduction")


def chance_zone(folder):
    """Where the models that find no more lesions than chance start, in points lost, or None if they do not lie apart from the others."""
    t = pd.concat([pd.read_csv(folder / f / "models.csv") for f in ("canary_primary", "canary_extension")])
    above = t["above_chance"].astype(bool)
    lost = 100 * t["loss_b_all"]
    if above.all():
        return None
    start = 5 * np.floor(lost[~above].min() / 5)
    return float(start) if above.sum() == 0 or lost[above].max() < start else None


# ---- figures -------------------------------------------------------------------------------------------------------------------

def figure_1(out):
    """A drawing of the idea. The 'rebuilt' slice is drawn by hand (lesion filled in, slightly blurred); the model is not run."""
    seed, limit = 7, 0.12
    scan, lesion = make_slice(np.random.default_rng(seed), lesion_radius=9)
    healthy, _ = make_slice(np.random.default_rng(seed))  # the same slice before the lesion is added
    grain = gaussian_filter(np.random.default_rng(1).standard_normal(scan.shape), 1.2)
    rebuilt = np.clip(gaussian_filter(healthy, 0.8) + 0.02 * grain / grain.std() * (healthy > 0), 0, 1)
    score = np.abs(scan - rebuilt) * (scan > 0)
    flagged = score > limit
    fig, axes = plt.subplots(1, 4, figsize=(12, 4.1))
    fig.subplots_adjust(left=0.02, right=0.98, top=0.76, bottom=0.13, wspace=0.06)
    titles = ["1. Scan", "2. Rebuilt \"healthy\" version", "3. Anomaly map: the difference", "4. Flagged: above the threshold"]
    notes = ["A dark spot stands for a lesion", "The detector fills in what it expects", "Brighter = more unusual", "Red = flagged, outline = the true lesion"]
    for ax, picture, title, note in zip(axes, (scan, rebuilt, score, scan), titles, notes):
        ax.imshow(picture, cmap="magma" if picture is score else "gray", vmin=0, vmax=score.max() if picture is score else 1)
        ax.set_title(title, fontsize=11)
        ax.set_xlabel(note)
        ax.set_xticks([]), ax.set_yticks([]), ax.grid(False)
        ax.spines[:].set_visible(False)
    axes[3].imshow(np.dstack([np.full(scan.shape, v) for v in (0.93, 0.28, 0.28)] + [0.8 * flagged]))
    axes[3].contour(lesion, [0.5], colors="white", linewidths=1.3)
    fig.text(0.02, 0.93, "How the detector works", fontsize=14, weight="bold")
    fig.text(0.02, 0.87, SCHEMATIC, fontsize=11, color=SOFT)
    table = pd.DataFrame({"quantity": ["random seed of the made-up slice", "threshold used in the drawing", "lesion pixels", "flagged pixels", "flagged pixels on the lesion"],
                          "value": [seed, limit, int(lesion.sum()), int(flagged.sum()), int((flagged & lesion).sum())]})
    finish(fig, "figure_1_how_it_works", table, "made-up picture (src/bmdr/synthetic.py); " + SCHEMATIC + "; no model was run", out)


def figure_2(models, x, out):
    """The change is drawn, not the share, so that the saved interval of the change and the noise floor can be read against each other."""
    base = models[(models["model"] == "undamaged_seed0") & (models["size"] == "all")].iloc[0]
    fig, axes = plt.subplots(2, 3, figsize=(12, 8.2), sharey="row", width_ratios=[6, 7, 7])
    fig.subplots_adjust(left=0.075, right=0.985, top=0.83, bottom=0.07, wspace=0.06, hspace=0.42)
    rows = []
    for r, (short, policy) in enumerate((("a", A), ("b", B))):
        start = base[f"found_{short}"]
        for ax, kind in zip(axes[r], KINDS):
            g = level_axis(ax, models, x, kind)
            floor = g[f"floor_{short}"].iloc[0]
            ax.axhspan(-floor, floor, color=BAND, zorder=0)
            ax.axhline(0, color=SOFT, lw=1, zorder=1)
            for _, m in g.iterrows():
                low, high = m[f"change_{short}_low"], m[f"change_{short}_high"]
                ax.plot([m["x"]] * 2, [low, high], color=COLOUR[kind], lw=2, zorder=3, solid_capstyle="round")
                marker(ax, m["x"], m[f"change_{short}"], COLOUR[kind], m["set"])
                if m[f"beyond_floor_{short}"] and (g["level"] == m["level"]).sum() == 1:
                    up = m[f"change_{short}"] > 0 or m[f"change_{short}"] < -25  # keep the text off the zero line
                    ax.annotate(f"{m[f'found_{short}']:.1f}%" + ("\ncollapsed" if m["status"] == "collapsed" else ""), (m["x"], high if up else low), xytext=(0, 5 if up else -5), textcoords="offset points", ha="center",
                                va="bottom" if up else "top", fontsize=8.5, color=SOFT)
                rows.append({"policy": policy, "model": m["model"], "label": m["label"], "damage": kind, "level": m["level"], "draw": m["draw"], "set": m["set"],
                             "undamaged_found": start, "found": m[f"found_{short}"], "change": m[f"change_{short}"], "interval_low": low, "interval_high": high,
                             "noise_floor": floor, "beyond_floor": m[f"beyond_floor_{short}"], "status": m["status"]})
            for level, d in g.groupby("level", sort=False):
                if len(d) > 1:  # several draws of one level share one label
                    ax.annotate(" / ".join(f"{v:.1f}" for v in d[f"found_{short}"]) + "%", (d["x"].mean() + 0.45, d[f"change_{short}" + ("_high" if short == "a" else "_low")].agg("max" if short == "a" else "min")),
                                xytext=(0, 5 if short == "a" else -5), textcoords="offset points", ha="right", va="bottom" if short == "a" else "top", fontsize=8.5, color=SOFT)
            every = everything(models)
            ax.set_ylim(limits((-32, 64) if short == "a" else (-55, 10), every[f"change_{short}_low"], every[f"change_{short}_high"]))
            ax.set_xlabel(AXIS[kind])
            ax.set_title(KINDS[kind], color=INK)
        axes[r, 0].set_ylabel("Change in lesions found\n(percentage points)")
        axes[r, 0].text(0, 1.17, POLICY[policy], transform=axes[r, 0].transAxes, fontsize=12, weight="bold")
        axes[r, 1].text(0.35, 1.17, f"0 = undamaged model, which finds {start:.1f}%." + (" Higher is not better on its own: see Figure 3" if short == "a" else ""),
                        transform=axes[r, 1].transAxes, fontsize=10, color=SOFT)
    fig.text(0.01, 0.967, "Lesions found at each damage level, compared with the undamaged model", fontsize=14, weight="bold")
    fig.legend(handles=[*set_key(models), Line2D([], [], color=SOFT, lw=2, label="95% interval"), Patch(color=BAND, label="Noise floor"),
                        Line2D([], [], ls="", marker=f"${base['found_a']:.1f}\\%$", ms=24, color=SOFT, mew=0, label="Share found, where the change is beyond the floor")],
               loc="upper left", bbox_to_anchor=(0.004, 0.957), ncol=5, frameon=False, fontsize=9, handletextpad=0.6, columnspacing=1.2)
    finish(fig, "figure_2_lesions_found", pd.DataFrame(rows), ENDS, out)


def figure_3(models, x, out):
    base = models[(models["model"] == "undamaged_seed0") & (models["size"] == "all")].iloc[0]
    series = {"found": ("Lesions found", INK, "o"), "healthy": ("Healthy brain flagged by mistake", "#dc3c3d", "s")}
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.9), sharey=True, width_ratios=[7, 8, 8])
    fig.subplots_adjust(left=0.065, right=0.985, top=0.79, bottom=0.12, wspace=0.06)
    rows = []
    for ax, kind in zip(axes, KINDS):
        g = level_axis(ax, models, x, kind)
        ticks = [t.get_text() for t in ax.get_xticklabels()]
        ax.set_xticks(range(-1, len(ticks)), ["none", *ticks])
        ax.set_xlim(-1.5, len(ticks) - 0.4)
        for what, (name, colour, shape) in series.items():
            column, change, start = ("found_a", "change_a", base["found_a"]) if what == "found" else ("healthy_flagged_a", "change_healthy_a", base["healthy_flagged_a"])
            line = g.groupby("level", sort=False)[column].mean()
            ax.plot(range(-1, len(line)), [start, *line], color=colour, lw=1.5, alpha=0.45, zorder=2)
            marker(ax, -1, start, colour, "planned", 60, "D" if what == "found" else "D")
            rows.append({"damage": kind, "model": "undamaged_seed0", "label": "Undamaged", "set": "reference", "measure": name, "percent": start})
            for _, m in g.iterrows():
                low, high = start + m[f"{change}_low"], start + m[f"{change}_high"]
                ax.plot([m["x"]] * 2, [low, high], color=colour, lw=2, zorder=3)
                marker(ax, m["x"], m[column], colour, m["set"], shape=shape)
                rows.append({"damage": kind, "model": m["model"], "label": m["label"], "set": m["set"], "measure": name, "percent": m[column], "interval_low": low, "interval_high": high})
        ax.set_title(KINDS[kind])
        ax.set_xlabel(AXIS[kind])
        ax.set_ylim(-3, 104)
    p50, false = false_finds(models)
    if p50 is not None:
        at, line = x["pruning_50"], {"arrowstyle": "-", "color": SOFT, "lw": 0.8, "shrinkB": 6}
        axes[1].annotate(f"{p50['found_a']:.0f}% of lesions " + ("\"found\"" if false else "found"), (at, p50["found_a"]), xytext=(1.0, 95), fontsize=9, va="center", arrowprops=line)
        axes[1].annotate(f"while {p50['healthy_flagged_a']:.0f}% of healthy\nbrain is flagged", (at, p50["healthy_flagged_a"]), xytext=(3.6, 25), fontsize=9, va="center", arrowprops=line)
    axes[0].set_ylabel("Percent")
    fig.text(0.01, 0.945, "With the old threshold, heavy pruning seems to find more lesions, but it flags far more healthy brain too" if false
             else "Lesions found and healthy brain flagged, with the old threshold", fontsize=14, weight="bold")
    fig.legend(handles=[*(Line2D([], [], marker=s, ls="-", color=c, mec="white", ms=8, lw=1.5, label=n) for n, c, s in series.values()), *set_key(models)],
               loc="upper left", bbox_to_anchor=(0.004, 0.925), ncol=4, frameon=False, fontsize=9, handletextpad=0.5, columnspacing=1.4)
    finish(fig, "figure_3_found_and_false_alarms", pd.DataFrame(rows), ENDS + "; policy (a); interval = undamaged value + the saved interval of the change", out)


def figure_4(models, out):
    g = models[(models["size"] == "all") & (models["damage"] != "none")]
    floor = g["floor_b"].iloc[0]
    fig, ax = plt.subplots(figsize=(9.5, 6))
    fig.subplots_adjust(left=0.085, right=0.98, top=0.81, bottom=0.1)
    ax.axhspan(-floor, floor, color=BAND, zorder=0)
    ax.axhline(0, color=SOFT, lw=1, zorder=1)
    for _, m in g.sort_values("set").iterrows():  # extension first, so planned points stay visible
        ax.plot([m["weight_change"]] * 2, [-m["change_b_high"], -m["change_b_low"]], color=COLOUR[m["damage"]], lw=2, zorder=3)
        marker(ax, m["weight_change"], -m["change_b"], COLOUR[m["damage"]], m["set"], 60)
    place = {"noise_0.17_draw0": (10, 10, "left"), "pruning_40": (-10, 2, "right"), "pruning_30": (-10, 0, "right"), "quantization_4": (11, -2, "left"), "quantization_3": (10, -9, "left"),
             "pruning_10": (7, 9, "left"), "pruning_20": (9, 4, "left"), "noise_0.3_draw1": (11, 0, "left"), "pruning_70": (20, 36, "right")}
    pair = matched_pair(models)
    bold = {m["model"] for m in pair} if pair else set()
    for name in [n for n in {**place, **dict.fromkeys(sorted(bold))} if n in set(g["model"])]:  # a model may not have been run
        dx, dy, side = place.get(name, (10, 8, "left"))
        m = g[g["model"] == name].iloc[0]
        draws = ((g["damage"] == m["damage"]) & (g["level"] == m["level"])).sum()
        text = f"{m['label'].split(',')[0]}, {draws} draws" if draws > 1 and name not in bold else m["label"] + (" (collapsed)" if m["status"] == "collapsed" else "")
        ax.annotate(text, (m["weight_change"], -m["change_b"]), xytext=(dx, dy), textcoords="offset points", ha=side, va="center", fontsize=9,
                    weight="bold" if name in bold else "normal")
    ax.set_xlabel("Size of the weight change (% of the size of the weights)")
    ax.set_ylabel("Lesions no longer found after recalibration (percentage points)")
    ax.set_xlim(limits((-1, 48), g["weight_change"], g["weight_change"]))
    ax.set_ylim(limits((-5, 57), -g["change_b_high"], -g["change_b_low"]))
    fig.text(0.012, 0.95, "The kind of damage matters, not only the amount" if pair else "Size of the weight change and detection lost", fontsize=14, weight="bold")
    fig.legend(handles=[*(Line2D([], [], marker="o", ls="", color=COLOUR[k], ms=8, mec="white", label=v) for k, v in KINDS.items()), Patch(color=BAND, label="Noise floor"), *set_key(models),
                        Line2D([], [], color=SOFT, lw=2, label="95% interval")],
               loc="upper left", bbox_to_anchor=(0.003, 0.935), ncol=4, frameon=False, fontsize=9, handletextpad=0.5, columnspacing=1.4)
    table = g[["model", "label", "damage", "level", "draw", "set", "weight_change"]].assign(
        loss_b=-g["change_b"], interval_low=-g["change_b_high"], interval_high=-g["change_b_low"], noise_floor=g["floor_b"], beyond_floor=g["beyond_floor_b"])
    finish(fig, "figure_4_weight_change_and_loss", table, "results/stage2/endpoints.csv (E1, policy b, all; relative_change); loss = minus the change", out)


def figure_5(models, x, out):
    fig, axes = plt.subplots(1, 3, figsize=(12, 5), sharey=True, width_ratios=[7, 8, 8])
    fig.subplots_adjust(left=0.065, right=0.985, top=0.75, bottom=0.12, wspace=0.06)
    rows = []
    for ax, kind in zip(axes, KINDS):
        level_axis(ax, models, x, kind)
        for i, (size, colour) in enumerate(SIZES.items()):
            base = models[(models["model"] == "undamaged_seed0") & (models["size"] == size)].iloc[0]
            g = models[(models["damage"] == kind) & (models["size"] == size)].assign(x=lambda t: t["model"].map(x))
            shift = 0.13 * (i - 1) if kind != "noise" else 0.05 * (i - 1)
            line = g.groupby("level", sort=False)["found_b"].mean()
            ax.plot(np.arange(-1, len(line)) + shift, [base["found_b"], *line], color=colour, lw=1.5, alpha=0.5, zorder=2)
            marker(ax, -1 + shift, base["found_b"], colour, "planned", 44, "D")
            rows.append({"damage": kind, "model": "undamaged_seed0", "label": "Undamaged", "set": "reference", "size": size, "lesions": base["lesions"], "found_b": base["found_b"], "interval_low": base["found_b_low"],
                         "interval_high": base["found_b_high"]})
            ax.plot([-1 + shift] * 2, [base["found_b_low"], base["found_b_high"]], color=colour, lw=1.4, alpha=0.8, zorder=3)
            for _, m in g.iterrows():
                low, high = m["found_b_low"], m["found_b_high"]
                ax.plot([m["x"] + shift] * 2, [low, high], color=colour, lw=1.4, alpha=0.8, zorder=3)
                marker(ax, m["x"] + shift, m["found_b"], colour, m["set"], 34)
                rows.append({"damage": kind, "model": m["model"], "label": m["label"], "set": m["set"], "size": size, "lesions": m["lesions"], "found_b": m["found_b"], "interval_low": low,
                             "interval_high": high, "change_b": m["change_b"], "noise_floor": m["floor_b"], "beyond_floor": m["beyond_floor_b"]})
        ticks = [t.get_text() for t in ax.get_xticklabels()]
        ax.set_xticks(range(-1, len(ticks)), ["none", *ticks])
        ax.set_xlim(-1.5, len(ticks) - 0.4)
        ax.set_title(KINDS[kind])
        ax.set_xlabel(AXIS[kind])
        ax.set_ylim(-3, 104)
    axes[0].set_ylabel("Lesions found after recalibration (%)")
    count = models[models["model"] == "undamaged_seed0"].set_index("size")["lesions"]
    fig.text(0.01, 0.945, "Lesions found by size, after recalibration", fontsize=14, weight="bold")
    fig.legend(handles=[*(Line2D([], [], marker="o", color=c, mec="white", ms=8, lw=1.5, label=f"{s.capitalize()} ({count[s]} lesions)") for s, c in SIZES.items()),
                        Line2D([], [], color=SOFT, lw=1.4, label="95% interval of the share"), *set_key(models)],
               loc="upper left", bbox_to_anchor=(0.004, 0.93), ncol=4, frameon=False, fontsize=9, handletextpad=0.5, columnspacing=1.4)
    finish(fig, "figure_5_lesion_size", pd.DataFrame(rows), "results/stage2/<model>/summary_lesions.csv; results/stage2/endpoints.csv (E1, policy b, by size)", out)


def canary_points(folder):
    """The plotted points: 12 models for the primary analysis; 20 levels for the extended one, with the noise 0.3 draws averaged."""
    first = pd.read_csv(folder / "canary_primary" / "models.csv").assign(analysis="primary", set="planned", source="results/stage3/canary_primary/models.csv")
    more = pd.read_csv(folder / "canary_extension" / "levels.csv").assign(analysis="extended", source="results/stage3/canary_extension/levels.csv")
    old = set(zip(first["damage"], first["level"]))
    more["set"] = ["mixed" if n > 1 else "planned" if key in old else "extension" for key, n in zip(zip(more["damage"], more["level"]), more["draws"])]
    keep = ["analysis", "damage", "level", "set", "loss_b_all", *(f"signal_{s}" for s in SIGNALS), "source"]
    t = pd.concat([first[keep], more[keep]], ignore_index=True)
    t.insert(3, "label", [label(d, v).split(",")[0] for d, v in zip(t["damage"], t["level"])])
    return t.assign(loss_b_all=100 * t["loss_b_all"]).rename(columns={"loss_b_all": "loss_b_points"})


def figure_6(folder, out):
    points = canary_points(folder)
    corrected = (folder / "canary_primary_correction" / "verdict.csv").exists()  # only the original study has it; new runs include the fix already
    used = {"primary": "canary_primary_correction" if corrected else "canary_primary", "extended": "canary_extension"}
    verdict = {a: pd.read_csv(folder / w / "verdict.csv").query("version == 'all_models'").set_index("signal") for a, w in used.items()}
    fig, axes = plt.subplots(2, 5, figsize=(15, 8.4), sharey=True, sharex="col")
    fig.subplots_adjust(left=0.05, right=0.99, top=0.81, bottom=0.13, wspace=0.07, hspace=0.42)
    n = {a: v[["models", "levels"]].iloc[0] for a, v in verdict.items()}
    heading = {"primary": f"Primary analysis: {n['primary']['models']} planned models, main rules fixed before any damaged model ran (confirmatory)",
               "extended": f"Extended analysis: {n['extended']['models']} models at {n['extended']['levels']} levels, pre-declared after seeing Blocks 1 to 3, not a second confirmation"}
    if is_reproduction(folder):
        heading = {"primary": f"Reproduction of the primary analysis: {n['primary']['models']} planned models",
                   "extended": f"Reproduction of the extended analysis: {n['extended']['models']} models at {n['extended']['levels']} levels"}
    zone, (bottom, top) = chance_zone(folder), limits((-5, 52), points["loss_b_points"], points["loss_b_points"])
    for r, analysis in enumerate(used):
        t = points[points["analysis"] == analysis]
        for ax, (signal, title) in zip(axes[r], SIGNALS.items()):
            v = verdict[analysis].loc[signal]
            if zone is not None:
                ax.axhspan(zone, top, color="#f3f3f3", zorder=0)
            for _, m in t.iterrows():
                marker(ax, m[f"signal_{signal}"], m["loss_b_points"], COLOUR[m["damage"]], m["set"], 50)
                near = signal == "recon_error"  # there, pruning 10% and noise 0.3 lie side by side
                shifts = {"Pruning 10%": (-6, 11, "left") if signal == "mask_share" else (0, 11, "center"), "4 bits": (0, -12, "center"), "Noise 0.3": (5, -10, "left") if near else (0, -12, "center")}
                if m["label"] in shifts:
                    dx, dy, side = shifts[m["label"]]
                    ax.annotate(m["label"] + "*", (m[f"signal_{signal}"], m["loss_b_points"]), xytext=(dx, dy), textcoords="offset points", ha=side, va="center", fontsize=8.5)
            ax.set_xscale("log")
            ax.set_title(title, fontsize=10.5, pad=20)
            ax.text(0, 1.025, f"r = {v['correlation']:.2f} ({v['low']:.2f} to {v['high']:.2f})", transform=ax.transAxes, fontsize=9, color=SOFT)
            ax.set_ylim(bottom, top)
            if r == 1:
                ax.set_xlabel("Average change on\nhealthy scans (log scale)")
            ax.tick_params(labelbottom=True)
        axes[r, 0].set_ylabel("Lesions no longer found after\nrecalibration (percentage points)")
        axes[r, 0].text(0, 1.21, heading[analysis], transform=axes[r, 0].transAxes, fontsize=11.5, weight="bold")
        if zone is not None:
            axes[r, 0].text(0.03, (zone + top) / 2, "no better than chance", transform=axes[r, 0].get_yaxis_transform(), fontsize=8.5, color=SOFT, va="center")
    fig.text(0.008, 0.965, "Healthy-scan signals against detection lost", fontsize=14, weight="bold")
    fig.text(0.008, 0.018, "* Labels are exploratory and post hoc: these points were picked out after the original study's results were known. What they show in these results is described in the caption (overview.html).\n"
             "r = rank correlation with its 95% interval.", fontsize=9, color=SOFT, linespacing=1.4)
    fig.legend(handles=[*(Line2D([], [], marker="o", ls="", color=COLOUR[k], mec="white", ms=8, label=v) for k, v in KINDS.items()),
                        Line2D([], [], marker="o", ls="", mfc=SOFT, mec="white", ms=8, label="Planned level"),
                        Line2D([], [], marker="o", ls="", mfc="white", mec=SOFT, mew=1.8, ms=7, label="Extension level"),
                        Line2D([], [], marker="o", ls="", mfc="#c9c9c9", mec=COLOUR["noise"], mew=1.8, ms=7, label="Average of several draws")],
               loc="upper left", bbox_to_anchor=(0.002, 0.958), ncol=6, frameon=False, fontsize=9, handletextpad=0.4, columnspacing=1.6)
    stats = pd.concat([v.reset_index()[["signal", "correlation", "low", "high"]].assign(analysis=a) for a, v in verdict.items()])
    wide = stats.pivot(index="analysis", columns="signal")
    wide.columns = [f"{n}_{s}" for n, s in wide.columns]
    table = points.merge(wide.reset_index(), on="analysis")
    table["source"] += table["analysis"].map({a: f"; results/stage3/{w}/verdict.csv" for a, w in used.items()})
    finish(fig, "figure_6_canary_signals", table, None, out)
    return points, verdict


# ---- figures 7 to 15 -----------------------------------------------------------------------------------------------------------

ALIKE = {"pruning_40": "40% pruning", "quantization_4": "4 bits", "noise_0.17_draw0": "Noise 0.17"}  # a similar total weight change
LAYERS = {"Convolution": "o", "Shortcut": "D", "Down- or upsampling": "^", "Attention": "s", "Time embedding": "P"}
INSTABILITY = 20.2  # stated for the original study, not in any saved table: lesions whose decision differs in at least one of three undamaged runs, %
INSTABILITY_NOTE = "stated for the original study, not from a saved table"
STARRED = {("quantization", 4), ("noise", 0.3), ("pruning", 10)}  # picked out after the results were known
MAIN_SIGNALS = ["recon_error", "q99", "flagged_share"]  # large panels of Figure 13; the other signals go in its appendix
RULES = {0.1: ("10% rule (main)", INK, "o"), 0.5: ("50% rule (stricter)", "#8a4fbe", "s")}


PLACE = {("a", "pruning_10"): (9, -5, "left"), ("a", "pruning_20"): (8, -8, "left"), ("a", "pruning_30"): (0, 11, "center"), ("a", "pruning_40"): (-9, 4, "right"), ("a", "pruning_50"): (-9, -3, "right"),
         ("a", "pruning_60"): (9, -5, "left"), ("a", "pruning_70"): (-9, 6, "right"), ("a", "quantization_4"): (9, -4, "left"), ("a", "quantization_3"): (0, -12, "center"), ("a", "noise_0.17_draw0"): (0, 12, "center"),
         ("a", "noise_0.3_draw0"): (0, 12, "center"), ("b", "pruning_10"): (-2, -12, "center"), ("b", "pruning_20"): (0, -12, "center"), ("b", "pruning_30"): (8, -8, "left"), ("b", "pruning_40"): (-2, 24, "center"),
         ("b", "pruning_50"): (0, 12, "center"), ("b", "pruning_60"): (3, 12, "center"), ("b", "pruning_70"): (9, 5, "left"), ("b", "quantization_4"): (9, 0, "left"), ("b", "quantization_3"): (-4, 14, "right"),
         ("b", "noise_0.17_draw0"): (0, 12, "center"), ("b", "noise_0.3_draw0"): (0, 12, "center")}  # Figure 10: labels of the models that stand apart


def layer_group(tensor):
    """(part of the network, kind of layer) from the name of a weight tensor."""
    first, second = tensor.split(".")[:2]
    part = {"conv_in": "In", "time_embed": "Time", "middle_block": "Middle", "out": "Out"}.get(first) or f"{first.split('_')[0].capitalize()} {second}"
    kinds = (("time_emb", "Time embedding"), ("attention", "Attention"), ("skip_connection", "Shortcut"), ("sampler", "Down- or upsampling"))
    return part.strip(), next((kind for word, kind in kinds if word in tensor), "Convolution")


def main_rows(folder, name, file):
    """The rows of one saved table for the main result (oval counting, 1% pixel rule)."""
    t = pd.read_csv(folder / name / file)
    return t[(t["counting"] == MAIN["counting"]) & (t["rule"] == MAIN["rule"])]


def with_none(ax, models, x, kind):
    """The level axis of one damage kind, with a place for the undamaged model on the left."""
    g = level_axis(ax, models, x, kind)
    ticks = [t.get_text() for t in ax.get_xticklabels()]
    ax.set_xticks(range(-1, len(ticks)), ["none", *ticks])
    ax.set_xlim(-1.5, len(ticks) - 0.4)
    ax.set_title(KINDS[kind])
    ax.set_xlabel(AXIS[kind])
    return g


def about(m):
    return {"model": m["model"], "label": m["label"], "damage": m["damage"], "level": m["level"], "draw": m["draw"], "set": m["set"]}


def heading(fig, title, keys, columns, top):
    """Title and legend, placed as in Figures 2 to 5. top: height of the title."""
    inch = 1 / fig.get_figheight()
    fig.text(0.01, top, title, fontsize=14, weight="bold")
    fig.legend(handles=keys, loc="upper left", bbox_to_anchor=(0.004, top - 0.08 * inch), ncol=columns, frameon=False, fontsize=9, handletextpad=0.5, columnspacing=1.4)


def kind_keys():
    return [Line2D([], [], marker="o", ls="", color=COLOUR[k], mec="white", ms=8, label=v) for k, v in KINDS.items()]


def figure_7(folder, models, out):
    g = everything(models).set_index("model")
    chosen = [n for n in ALIKE if n in g.index]  # a model may not have been run
    fig, axes = plt.subplots(len(chosen), 1, figsize=(13, 1.6 + 2.75 * len(chosen)), sharex=True, sharey=True, squeeze=False)
    high = 1.6 + 2.75 * len(chosen)
    fig.subplots_adjust(left=0.06, right=0.99, top=1 - 1.3 / high, bottom=0.75 / high, hspace=0.32)
    tables = []
    for ax, name in zip(axes[:, 0], chosen):
        t = pd.read_csv(folder / name / "damage_check.csv")
        middle = json.loads((folder / name / "damage_check.json").read_text())["change_over_std_median"]
        m = g.loc[name]
        t["part"], t["layer_kind"] = zip(*map(layer_group, t["tensor"]))
        t["percent"] = 100 * t["change_over_std"]
        ax.axhline(100 * middle, color=SOFT, lw=1, ls="--", zorder=1)
        for i, r in t.iterrows():
            marker(ax, i, r["percent"], COLOUR[m["damage"]], m["set"], 34, LAYERS[r["layer_kind"]])
        for j, (part, block) in enumerate(t.groupby((t["part"] != t["part"].shift()).cumsum())):
            if j % 2:
                ax.axvspan(block.index[0] - 0.5, block.index[-1] + 0.5, color="#f6f6f6", zorder=0)
        if t["percent"].max() > 120 * middle:  # with noise every layer changes alike, so no layer stands out
            top = t.nlargest(3, "percent")
            for rank, (i, r) in enumerate(top.iterrows(), 1):
                ax.annotate(str(rank), (i, r["percent"]), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=8.5, weight="bold")
            names = [n.removesuffix(".weight").removesuffix(".conv") for n in top["tensor"]]
            ax.text(1, 1.03, "Largest: " + ", ".join(f"{k} = {n}" for k, n in enumerate(names, 1)), transform=ax.transAxes, ha="right", fontsize=8.5, color=SOFT)
        ax.set_title(f"{ALIKE[name]}: total weight change {m['weight_change']:.1f}%, lesions found {m['found_b']:.1f}%")
        ax.grid(axis="x", visible=False)
        tables.append(t[["model", "tensor", "part", "layer_kind", "weights", "percent"]].rename(columns={"percent": "change_over_std_percent"}).assign(
            median_layer_percent=100 * middle, set=m["set"], total_weight_change=m["weight_change"], found_b=m["found_b"], change_b=m["change_b"],
            source=f"results/stage2/{name}/damage_check.csv; results/stage2/{name}/damage_check.json; {ENDS}"))
    blocks = [(b.index.values.mean(), b["part"].iloc[0]) for _, b in t.groupby((t["part"] != t["part"].shift()).cumsum())]
    axes[-1, 0].set_xticks([b[0] for b in blocks], [("\n" if b[1] == "Time" else "") + b[1] for b in blocks])  # Time sits close to In
    axes[-1, 0].set_xlim(-1.2, len(t) + 0.2)
    axes[-1, 0].set_ylim(0, 1.12 * max(t["change_over_std_percent"].max() for t in tables))
    axes[-1, 0].set_xlabel("Weight layers in the order they are listed in the model, from input to output")
    axes[len(chosen) // 2, 0].set_ylabel("Weight change in the layer\n(% of that layer's weight spread)")
    heading(fig, "Which layers carry the weight change (observational, not a proven cause)",
            [*(Line2D([], [], marker=s, ls="", color=SOFT, mec="white", ms=7, label=k) for k, s in LAYERS.items()), Line2D([], [], color=SOFT, lw=1, ls="--", label="Middle (median) layer"), *set_key(models)], 4, 1 - 0.35 / high)
    finish(fig, "figure_7_weight_change_by_layer", pd.concat(tables), None, out)


def figure_8(folder, models, x, out):
    ends = pd.read_csv(folder / "endpoints.csv").query("endpoint == 'E3' and size == 'all'").set_index(["model", "policy", "what"])
    fig, axes = plt.subplots(2, 3, figsize=(12, 9), sharey=True, width_ratios=[6, 7, 7])
    fig.subplots_adjust(left=0.075, right=0.985, top=0.79, bottom=0.065, wspace=0.06, hspace=0.42)
    rows = []
    for r, policy in enumerate((A, B)):
        for ax, kind in zip(axes[r], KINDS):
            g = level_axis(ax, models, x, kind)
            for _, m in g.iterrows():
                for what, sign in (("gained", 1), ("lost", -1)):
                    e = ends.loc[(m["model"], policy, what)]
                    value, low, high, floor = (100 * e[c] for c in ("value", "low", "high", "floor"))
                    ax.plot([m["x"]] * 2, [sign * low, sign * high], color=COLOUR[kind], lw=2, zorder=3, solid_capstyle="round")
                    marker(ax, m["x"], sign * value, COLOUR[kind], m["set"], shape="^" if sign > 0 else "v")
                    rows.append({"policy": policy, **about(m), "what": what, "percent_of_lesions": value, "interval_low": low, "interval_high": high, "noise_floor": floor, "beyond_floor": bool(e["beyond"]),
                                 "stated_instability": INSTABILITY, "stated_instability_origin": INSTABILITY_NOTE})
            ax.axhspan(-floor, floor, color=BAND, zorder=0)
            ax.axhline(0, color=SOFT, lw=1, zorder=1)
            for sign in (1, -1):
                ax.axhline(sign * INSTABILITY, color=INK, lw=1, ls="--", zorder=1)
            ax.set_xlabel(AXIS[kind])
            ax.set_title(KINDS[kind])
        axes[r, 0].set_ylabel("Share of all lesions (%)\nlost below 0, gained above 0")
        axes[r, 0].text(0, 1.17, POLICY[policy], transform=axes[r, 0].transAxes, fontsize=12, weight="bold")
    t = pd.DataFrame(rows)
    low, high = limits((-58, 58), -t.loc[t["what"] == "lost", "interval_high"], t.loc[t["what"] == "gained", "interval_high"])
    axes[0, 0].set_ylim(low, high)
    for ax in axes.flat:
        ax.yaxis.set_major_formatter(lambda v, _: f"{abs(v):g}")
    heading(fig, "Lesions lost and gained compared with the undamaged model",
            [Line2D([], [], marker="^", ls="", color=SOFT, mec="white", ms=8, label="Gained: missed before, found now"), Line2D([], [], marker="v", ls="", color=SOFT, mec="white", ms=8, label="Lost: found before, missed now"),
             Patch(color=BAND, label="Noise floor, one direction (saved)"), Line2D([], [], color=INK, lw=1, ls="--", label=f"{INSTABILITY}% sampling instability ({INSTABILITY_NOTE})"),
             *set_key(models), Line2D([], [], color=SOFT, lw=2, label="95% interval")], 3, 0.962)
    finish(fig, "figure_8_lesions_lost_and_gained", t, "results/stage2/endpoints.csv (E3, all); set and label as in Figure 2", out)


def figure_9(folder, models, out):
    known = everything(models).set_index("model")
    t = pd.read_csv(folder / "canary_extension" / "models.csv")
    t = t.assign(label=t["model"].map(known["label"]), set=t["model"].map(known["set"]), loss_b_points=100 * t["loss_b_all"], starred=[(d, v) in STARRED for d, v in zip(t["damage"], t["level"])])
    fig, axes = plt.subplots(2, 3, figsize=(13, 9), sharey=True)
    fig.subplots_adjust(left=0.065, right=0.99, top=0.87, bottom=0.11, wspace=0.12, hspace=0.36)
    zone, (bottom, top) = chance_zone(folder), limits((-5, 52), t["loss_b_points"], t["loss_b_points"])
    for ax, (signal, title) in zip(axes.flat, SIGNALS.items()):
        if zone is not None:
            ax.axhspan(zone, top, color="#f3f3f3", zorder=0)
            ax.text(0.03, (zone + top) / 2, "no better than chance", transform=ax.get_yaxis_transform(), fontsize=8.5, color=SOFT, va="center")
        for _, m in t.sort_values("set").iterrows():  # extension first, so planned points stay visible
            at = (m[f"signal_{signal}"], m["loss_b_points"])
            marker(ax, *at, COLOUR[m["damage"]], m["set"], 50)
            if m["starred"]:
                ax.scatter(*at, s=150, facecolor="none", edgecolor=INK, linewidth=0.9, zorder=5)
        ax.set_xscale("log")
        ax.set_ylim(bottom, top)
        names = {"quantization": ("4 bits*", (-14, 0), "right"), "pruning": ("Pruning 10%*", (-4, 22), "center"), "noise": ("Noise 0.3*", (0, 20), "center")}
        for kind, (text, shift, side) in names.items():
            d = t[t["starred"] & (t["damage"] == kind)]
            if len(d):
                m = d.loc[d["loss_b_points"].idxmax()]
                if m[f"signal_{signal}"] == t[f"signal_{signal}"].min():  # keep the text inside the panel
                    shift, side = (-8, shift[1]), "left"
                ax.annotate(text + (f" ({len(d)} draws)" if len(d) > 1 else ""), (m[f"signal_{signal}"], m["loss_b_points"]), xytext=shift, textcoords="offset points", ha=side, va="center", fontsize=8.5)
        ax.set_title(title)
        ax.set_xlabel("Average change on healthy scans (log scale)")
        ax.tick_params(labelleft=True)
    for ax in axes[:, 0]:
        ax.set_ylabel("Lesions no longer found after\nrecalibration (percentage points)")
    axes[1, 2].set_axis_off()
    axes[1, 2].legend(handles=[*kind_keys(), *set_key(models), Line2D([], [], marker="o", ls="", mfc="none", mec=INK, ms=12, mew=0.9, label="* Exploratory and post hoc label")], loc="upper left", frameon=False, fontsize=9.5, labelspacing=1)
    fig.text(0.01, 0.952, "Healthy-scan signals against detection lost, one dot per model", fontsize=14, weight="bold")
    fig.text(0.01, 0.918, "Exploratory view of all models. The tests, with their correlations, are in Figure 6.", fontsize=10, color=SOFT)
    fig.text(0.01, 0.022, "* 4 bits, noise 0.3 and 10% pruning are labelled as exploratory and post hoc: they were picked out after the original study's results were known.", fontsize=9, color=SOFT)
    table = t[["model", "label", "damage", "level", "damage_seed", "set", "loss_b_points", *(f"signal_{s}" for s in SIGNALS), "starred"]].rename(columns={"damage_seed": "draw", "starred": "exploratory_post_hoc_label"})
    finish(fig, "figure_9_canary_scatter", table, "results/stage3/canary_extension/models.csv", out)


def figure_10(models, out):
    base = models[(models["model"] == "undamaged_seed0") & (models["size"] == "all")].iloc[0]
    fig, axes = plt.subplots(1, 2, figsize=(12, 6), sharey=True)
    fig.subplots_adjust(left=0.065, right=0.985, top=0.74, bottom=0.11, wspace=0.07)
    rows = []
    for ax, short, policy in zip(axes, "ab", (A, B)):
        across, up = f"healthy_flagged_{short}", f"found_{short}"
        for kind in KINDS:
            g = everything(models).query("damage == @kind")
            line = g.groupby("level", sort=False)[[across, up]].mean()
            ax.plot([base[across], *line[across]], [base[up], *line[up]], color=COLOUR[kind], lw=1.5, alpha=0.45, zorder=2)
            for _, m in g.iterrows():
                marker(ax, m[across], m[up], COLOUR[kind], m["set"])
                if (short, m["model"]) in PLACE:
                    dx, dy, side = PLACE[short, m["model"]]
                    ax.annotate(m["label"].split(",")[0].replace("Pruning ", ""), (m[across], m[up]), xytext=(dx, dy), textcoords="offset points", ha=side, va="center", fontsize=8.5, color=SOFT)
        marker(ax, base[across], base[up], INK, "planned", 70, "D")
        rows += [{"policy": policy, **about(m), "healthy_flagged": m[across], "found": m[up]} for _, m in models[models["size"] == "all"].iterrows()]
        ax.set_ylim(-3, 104)
        ax.set_title(POLICY[policy], pad=24)
        ax.text(0, 1.02, "Log scale: false alarms rise a lot" if short == "a" and everything(models)[across].max() > 5 * base[across] else "Log scale" if short == "a" else "Narrow scale: the axis is not the same as on the left", transform=ax.transAxes, fontsize=9.5, color=SOFT)
        ax.set_xlabel("Healthy brain flagged by mistake (%)")
    axes[0].set_xscale("log")
    ticks = [v for v in (0.5, 1, 2, 5, 10, 20, 50, 100) if axes[0].get_xlim()[0] <= v <= axes[0].get_xlim()[1]]
    axes[0].set_xticks(ticks, [f"{v:g}" for v in ticks])
    axes[0].minorticks_off()
    axes[0].set_ylabel("Lesions found (%)")
    heading(fig, "Detection against false alarms", [*kind_keys(), Line2D([], [], marker="D", ls="", color=INK, mec="white", ms=8, label="Undamaged"), *set_key(models)], 4, 0.945)
    finish(fig, "figure_10_detection_and_false_alarms", pd.DataFrame(rows), "results/stage2/<model>/summary_lesions.csv; results/stage2/<model>/summary_false_alarms.csv", out)


def figure_11(folder, models, x, out):
    names = models[models["size"] == "all"]["model"]
    saved = pd.concat([main_rows(folder, n, "summary_lesions.csv").query("policy == @B and size == 'all' and overlap == 0.1").assign(model=n) for n in names]).set_index("model")
    fig, axes = plt.subplots(2, 3, figsize=(12, 8.2), sharey=True, width_ratios=[7, 8, 8])
    fig.subplots_adjust(left=0.075, right=0.985, top=0.83, bottom=0.07, wspace=0.06, hspace=0.42)
    rows, base = [], models[(models["model"] == "undamaged_seed0") & (models["size"] == "all")].iloc[0]
    parts = {"minus_chance": "Beyond chance: found minus the share \"found\" by other patients' maps", "minus_mirror": "Beyond the mirror check: found minus the share \"found\" at the mirrored place"}
    for r, (column, text) in enumerate(parts.items()):
        for ax, kind in zip(axes[r], KINDS):
            g = with_none(ax, models, x, kind)
            ax.axhline(0, color=SOFT, lw=1, zorder=1)
            for _, m in [(0, pd.concat([base, pd.Series({"x": -1})])), *g.iterrows()]:
                value, low, high = (100 * saved.loc[m["model"], c] for c in (column, column + "_low", column + "_high"))
                none = m["model"] == "undamaged_seed0"
                ax.plot([m["x"]] * 2, [low, high], color=INK if none else COLOUR[kind], lw=2, zorder=3, solid_capstyle="round")
                marker(ax, m["x"], value, INK if none else COLOUR[kind], "planned" if none else m["set"], shape="D" if none else "o")
                if not none or kind == "quantization":  # the undamaged model is drawn in all three panels but listed once
                    rows.append({**about(m), "baseline": column.removeprefix("minus_"), "found_minus_baseline": value, "interval_low": low, "interval_high": high})
        axes[r, 0].set_ylabel("Difference\n(percentage points)")
        axes[r, 0].text(0, 1.17, text, transform=axes[r, 0].transAxes, fontsize=12, weight="bold")
    t = pd.DataFrame(rows)
    axes[0, 0].set_ylim(limits((-20, 60), t["interval_low"], t["interval_high"]))
    heading(fig, "Lesions found beyond chance and beyond the mirror check, after recalibration",
            [Line2D([], [], marker="D", ls="", color=INK, mec="white", ms=8, label="Undamaged"), *set_key(models), Line2D([], [], color=SOFT, lw=2, label="95% interval")], 4, 0.967)
    finish(fig, "figure_11_beyond_chance_and_mirror", t, "results/stage2/<model>/summary_lesions.csv (policy b, all, 10% overlap)", out)


def figure_12(folder, models, x, out):
    every = models[models["size"] == "all"]
    saved = pd.concat([main_rows(folder, n, "summary_lesions.csv").query("policy == @B and size == 'all'").assign(model=n) for n in every["model"]]).set_index(["model", "overlap"])
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.9), sharey=True, width_ratios=[7, 8, 8])
    fig.subplots_adjust(left=0.065, right=0.985, top=0.75, bottom=0.12, wspace=0.06)
    rows = []
    for ax, kind in zip(axes, KINDS):
        g = with_none(ax, models, x, kind)
        for overlap, (name, colour, shape) in RULES.items():
            pick = saved.xs(overlap, level="overlap")
            line = g.assign(found=100 * g["model"].map(pick["found"])).groupby("level", sort=False)["found"].mean()
            ax.plot(range(-1, len(line)), [100 * pick.loc["undamaged_seed0", "found"], *line], color=colour, lw=1.5, alpha=0.45, zorder=2)
            for _, m in [*every[every["damage"] == "none"].assign(x=-1).iterrows(), *g.iterrows()]:
                value, low, high = (100 * pick.loc[m["model"], c] for c in ("found", "found_low", "found_high"))
                none = m["damage"] == "none"
                ax.plot([m["x"]] * 2, [low, high], color=colour, lw=2, zorder=3)
                marker(ax, m["x"], value, colour, "planned" if none else m["set"], shape="D" if none else shape)
                if not none or kind == "quantization":
                    rows.append({**about(m), "overlap_rule": overlap, "found_b": value, "interval_low": low, "interval_high": high})
    t = pd.DataFrame(rows)
    axes[0].set_ylim(limits((-2, 62), t["interval_low"], t["interval_high"]))
    axes[0].set_ylabel("Lesions found after recalibration (%)")
    heading(fig, "Lesions found under the 10% and the 50% overlap rule",
            [*(Line2D([], [], marker=s, color=c, mec="white", ms=8, lw=1.5, label=n) for n, c, s in RULES.values()), Line2D([], [], color=SOFT, lw=2, label="95% interval of the share"), *set_key(models)], 3, 0.94)
    finish(fig, "figure_12_overlap_rule", t, "results/stage2/<model>/summary_lesions.csv (policy b, all; the shares of found_10 and found_50 in lesions.csv)", out)


def figure_13(folder, models, out):
    every = models[models["size"] == "all"]
    place, ticks, spans, at = {}, [], {}, 0
    for kind, g in every.groupby("damage", sort=False):
        spans[kind] = (at, at + len(g) - 1)
        for i, (_, m) in enumerate(g.iterrows()):
            place[m["model"]] = at + i
            ticks.append((at + i, "none" if kind == "none" else f"{m['level']:g}"))
        at += len(g) + 0.8
    data = pd.concat([pd.read_csv(folder / n / "healthy_signals.csv")[["case", *SIGNALS]].assign(model=n) for n in every["model"]], ignore_index=True)
    rest = [s for s in SIGNALS if s not in MAIN_SIGNALS]
    fig = plt.figure(figsize=(13, 13.5))
    large = fig.add_gridspec(len(MAIN_SIGNALS), 1, left=0.055, right=0.99, top=0.9, bottom=0.31, hspace=0.32)
    lower = fig.add_gridspec(1, len(rest), left=0.055, right=0.99, top=0.23, bottom=0.03, wspace=0.13)
    panels = {s: fig.add_subplot(large[i]) for i, s in enumerate(MAIN_SIGNALS)} | {s: fig.add_subplot(lower[i]) for i, s in enumerate(rest)}
    for signal, ax in panels.items():
        small = signal in rest
        for _, m in every.iterrows():
            v = data.loc[data["model"] == m["model"], signal].to_numpy()
            side = np.random.default_rng(0).uniform(-0.3, 0.3, len(v))  # sideways spread only, so that dots do not hide each other
            colour = COLOUR.get(m["damage"], INK)
            filled = m["set"] != "extension"
            ax.scatter(place[m["model"]] + side, v, s=5 if small else 11, facecolor=colour if filled else "none", edgecolor="none" if filled else colour, linewidth=0.7, alpha=0.6, zorder=3)
        ax.set_xticks([t[0] for t in ticks], [t[1] for t in ticks], fontsize=6.5 if small else 9)
        ax.set_xlim(-0.7, at - 1.1)
        ax.set_ylim(bottom=0)
        ax.grid(axis="x", visible=False)
        ax.set_title(SIGNALS[signal], pad=8 if small else 20)
        for kind, (first, last) in spans.items():
            if not small and kind != "none":
                ax.text((first + last) / 2, 1.02, AXIS[kind], transform=ax.get_xaxis_transform(), ha="center", fontsize=9, color=COLOUR[kind])
    fig.text(0.01, 0.262, "Appendix: the other two signals", fontsize=12, weight="bold")
    heading(fig, "Healthy-scan signals, one dot per healthy scan",
            [Line2D([], [], marker="o", ls="", color=INK, mec="white", ms=8, label="Undamaged"), *kind_keys(), *set_key(models)], 6, 0.972)
    finish(fig, "figure_13_healthy_signals", data.merge(every[["model", "label", "damage", "level", "draw", "set"]], on="model"), "results/stage2/<model>/healthy_signals.csv", out)


def figure_14(folder, out):
    t = pd.read_csv(folder / "noise_floor.csv").query("policy == @B")
    sizes = {"all": INK, **SIZES}
    pairs = list(dict.fromkeys(zip(t["run_1"], t["run_2"])))
    runs = sorted({*t["run_1"], *t["run_2"]})
    fig, axes = plt.subplots(1, 3, figsize=(12, 5))
    fig.subplots_adjust(left=0.065, right=0.985, top=0.76, bottom=0.12, wspace=0.2)
    titles = {"found": "Lesions found by each run", "difference": "Difference between two runs", "flips": "Lesions whose decision differs"}
    seed = {r: "Seed " + r.removeprefix("undamaged_seed") for r in runs}
    for i, (size, colour) in enumerate(sizes.items()):
        g = t[t["size"] == size].set_index(["run_1", "run_2"])
        found = {**g["found_1"].droplevel(1).to_dict(), **g["found_2"].droplevel(0).to_dict()}
        shift = 0.07 * (i - 1.5)
        axes[0].plot([j + shift for j in range(len(runs))], [100 * found[r] for r in runs], color=colour, lw=1.5, alpha=0.45, zorder=2)
        for j, r in enumerate(runs):
            marker(axes[0], j + shift, 100 * found[r], colour, "planned")
        for ax, column in zip(axes[1:], ("difference", "flips")):
            for j, p in enumerate(pairs):
                marker(ax, j + shift, 100 * g.loc[p, column], colour, "planned")
    axes[0].set_xticks(range(len(runs)), [seed[r] for r in runs])
    for ax in axes[1:]:
        ax.set_xticks(range(len(pairs)), [f"{seed[a]} and {seed[b][5:]}" for a, b in pairs])
    for ax, (what, title), text in zip(axes, titles.items(), ("Lesions found (%)", "Percentage points", "Share of lesions (%)")):
        ax.set_title(title)
        ax.set_ylabel(text)
        ax.set_xlim(-0.5, 2.5)
        ax.grid(axis="x", visible=False)
        ax.set_ylim(0, 104 if what == "found" else 1.15 * 100 * t[what].max())
    count = t.drop_duplicates("size").set_index("size")["lesions"]
    heading(fig, "The undamaged model against itself: the baseline wobble",
            [Line2D([], [], marker="o", ls="", color=c, mec="white", ms=8, label=f"{s.capitalize()} ({count[s]} lesions)") for s, c in sizes.items()], 4, 0.94)
    table = t[["policy", "run_1", "run_2", "size", "lesions"]].assign(**{f"{c}_percent": 100 * t[c] for c in ("found_1", "found_2", "difference", "flips")})
    finish(fig, "figure_14_noise_floor", table, "results/stage2/noise_floor.csv", out)


def figure_15(folder, models, x, out):
    every = models[models["size"] == "all"].set_index("model")
    extra = [p.parent.name for p in sorted(folder.glob("undamaged_seed*/summary_false_alarms.csv"))]
    blobs = {n: main_rows(folder, n, "summary_false_alarms.csv").query("policy == @B and cohort == 'healthy_test'")["blobs_per_slice"].iloc[0] for n in dict.fromkeys([*extra, *every.index])}
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.9), sharey=True, width_ratios=[7, 8, 8])
    fig.subplots_adjust(left=0.065, right=0.985, top=0.77, bottom=0.12, wspace=0.06)
    for ax, kind in zip(axes, KINDS):
        g = with_none(ax, models, x, kind)
        line = g.assign(blobs=g["model"].map(blobs)).groupby("level", sort=False)["blobs"].mean()
        ax.plot(range(-1, len(line)), [blobs["undamaged_seed0"], *line], color=COLOUR[kind], lw=1.5, alpha=0.45, zorder=2)
        for n in extra:
            first = n == "undamaged_seed0"
            marker(ax, -1 if first else -1.25 if n.endswith("1") else -0.75, blobs[n], INK if first else "#8c8c8c", "planned", 60 if first else 34, "D")
        for _, m in g.iterrows():
            marker(ax, m["x"], blobs[m["model"]], COLOUR[kind], m["set"])
            ax.annotate(f"{blobs[m['model']]:.0f}", (m["x"], blobs[m["model"]]), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=8.5, color=SOFT)
    axes[0].set_ylim(0, max(50, 1.12 * max(blobs.values())))
    axes[0].set_ylabel("Separate false regions per healthy slice")
    heading(fig, "False regions per healthy slice, after recalibration",
            [Line2D([], [], marker="D", ls="", color=INK, mec="white", ms=8, label="Undamaged, seed 0"), Line2D([], [], marker="D", ls="", color="#8c8c8c", mec="white", ms=6, label="Undamaged, other seeds"), *set_key(models)], 4, 0.94)
    t = pd.DataFrame([{"model": n, "label": every["label"].get(n, "Undamaged, seed " + n[-1]), "set": every["set"].get(n, "reference"), "blobs_per_slice": v} for n, v in blobs.items()])
    finish(fig, "figure_15_false_regions", t, "results/stage2/<model>/summary_false_alarms.csv (policy b, healthy_test)", out)


def new_captions(models, stage2, stage3):
    """One line for each of Figures 7 to 15, in the same form as captions()."""
    again, study = is_reproduction(stage3), study_tag(models, is_reproduction(stage3))
    n = models[models["size"] == "all"]["lesions"].iloc[0]
    floor = 100 * pd.read_csv(stage2 / "endpoint_floor.csv").query("endpoint == 'E3' and size == 'all'").set_index("policy")["floor"]
    wobble = 100 * pd.read_csv(stage2 / "noise_floor.csv").query("policy == @B and size == 'all'")[["difference", "flips"]].max()
    scans = len(pd.read_csv(stage2 / "undamaged_seed0" / "healthy_signals.csv"))
    secondary = "Secondary measure. " + study
    return [("figure_7_weight_change_by_layer", "Figure 7. Weight change by layer", "Exploratory and observational, not a proven cause",
             "Each point is one layer's weight change, as a share of that layer's own weight spread, for models with a similar total change; <b>this only shows where the change sits, not that it causes the loss</b>."),
            ("figure_8_lesions_lost_and_gained", "Figure 8. Lesions lost and gained", study,
             f"Share of the {n} lesions that switched from found to missed (lost) or from missed to found (gained); the grey band is the largest one-direction share between two undamaged runs ({floor[A]:.1f}% and {floor[B]:.1f}%), while the dashed "
             f"{INSTABILITY}% ({INSTABILITY_NOTE}) counts lesions that differ in any of three undamaged runs, in either direction, so it is a looser guide."),
            ("figure_9_canary_scatter", "Figure 9. Healthy-scan signals and detection lost, one dot per model", "Exploratory" + ("" if again else ": the 12 planned models were tested in the confirmatory analysis in Figure 6") + ". Starred labels: exploratory and post hoc",
             "Each dot is one damaged model: further right means a larger change on healthy scans, higher means more lesions lost after recalibration."),
            ("figure_10_detection_and_false_alarms", "Figure 10. Detection against false alarms", study,
             "Up is more lesions found, right is more healthy brain flagged by mistake; lines join the levels of one damage type from mild to severe and only guide the eye, and the two panels use different horizontal scales."),
            ("figure_11_beyond_chance_and_mirror", "Figure 11. Lesions found beyond chance and beyond the mirror check", secondary,
             "How many more lesions are found, after recalibration, than by other patients' maps (top) or at the mirrored place in the same brain (bottom, usable lesions only); an interval that reaches or lies below zero means no detection beyond that check."),
            ("figure_12_overlap_rule", "Figure 12. Lesions found under two overlap rules", secondary,
             "Lesions found after recalibration when at least 10% of a lesion must be flagged (main rule) or at least 50% (stricter rule); lines only guide the eye."),
            ("figure_13_healthy_signals", "Figure 13. Healthy-scan signals, scan by scan", "Exploratory: a description, with no test behind it",
             f"Each dot is one of the {scans} healthy scans, showing the signal itself and not its change; which signals are large and which are in the appendix is a layout choice, not a ranking."),
            ("figure_14_noise_floor", "Figure 14. How much the undamaged model differs from itself", "Reference: undamaged runs only, after recalibration",
             f"The same undamaged model run three times with different random sampling: over all lesions, two runs differ by at most {wobble['difference']:.1f} points in the share found, yet up to {wobble['flips']:.1f}% of lesions change decision."),
            ("figure_15_false_regions", "Figure 15. False regions per healthy slice", secondary,
             "Average number of separate regions flagged by mistake in a healthy slice, after recalibration; the share of healthy brain flagged is in Figure 10, and no intervals were saved for this count.")]


# ---- table and overview -------------------------------------------------------------------------------------------------------

def model_table(models, out):
    t = models[models["size"] == "all"].drop(columns=["size"])
    t = t.assign(loss_b=-t["change_b"], loss_b_beyond_floor=t["beyond_floor_b"])
    columns = ["model", "label", "set", "status", "weight_change", "found_a", "found_b", "healthy_flagged_a", "healthy_flagged_b", "lost_a", "gained_a", "lost_b", "gained_b",
               "lost_a_beyond_floor", "gained_a_beyond_floor", "lost_b_beyond_floor", "gained_b_beyond_floor", "change_a", "beyond_floor_a", "floor_a", "loss_b", "loss_b_beyond_floor", "floor_b"]
    t = t[columns].assign(source=where(ENDS))
    t.to_csv(out / "table_all_models.csv", index=False)
    return t


def table_html(t, floors):
    def cell(value, beyond=False, sign=False):
        if pd.isna(value):
            return "<td></td>"
        text = f"{value:+.1f}" if sign else f"{value:.1f}"
        text = {"-0.0": "0.0", "+0.0": "0.0"}.get(text, text)
        return f"<td>{'<b>' + text + '</b>' if beyond is True else text}</td>"
    body = []
    for _, m in t.iterrows():
        name = html.escape(m["label"]) + (" (collapsed)" if m["status"] == "collapsed" else "")
        body.append(f"<tr class='{m['set']}'><th scope='row'>{name}</th><td class='l'>{m['set']}</td>" + cell(m["found_a"], m["beyond_floor_a"]) + cell(m["found_b"], m["loss_b_beyond_floor"])
                    + f"<td>{m['healthy_flagged_a']:.2f}</td><td>{m['healthy_flagged_b']:.2f}</td>"
                    + "".join(cell(m[c], m[c + "_beyond_floor"]) for c in ("lost_a", "gained_a", "lost_b", "gained_b"))
                    + cell(m["loss_b"], m["loss_b_beyond_floor"], True) + ("<td class='l'></td>" if m["set"] == "reference" else f"<td class='l'>{'beyond' if m['loss_b_beyond_floor'] else 'within'}</td>") + "</tr>")
    body.append(f"<tr class='floor'><th scope='row'>Noise floor</th><td></td><td>{floors['E1', A]:.1f}</td><td>{floors['E1', B]:.1f}</td><td>{floors['E2', A]:.2f}</td><td></td>"
                f"<td>{floors['E3', A]:.1f}</td><td>{floors['E3', A]:.1f}</td><td>{floors['E3', B]:.1f}</td><td>{floors['E3', B]:.1f}</td><td>{floors['E1', B]:.1f}</td><td></td></tr>")
    return ("<div class='scroll'><table><thead><tr><th rowspan='2'>Model</th><th rowspan='2'>Set</th><th colspan='2'>Lesions found, %</th><th colspan='2'>Healthy brain flagged, %</th>"
            "<th colspan='2'>Flips, policy (a)</th><th colspan='2'>Flips, policy (b)</th><th colspan='2'>Loss after recalibration</th></tr>"
            "<tr><th>(a)</th><th>(b)</th><th>(a)</th><th>(b)</th><th>lost</th><th>gained</th><th>lost</th><th>gained</th><th>points</th><th>noise floor</th></tr></thead><tbody>"
            + "".join(body) + "</tbody></table></div>")


def label_notes(models, points):
    """What the starred points of Figure 6 show. Signals are the primary analysis (draw 0)."""
    p = points[points["analysis"] == "primary"].set_index("label")
    planned = everything(models).query("set == 'planned'")
    beyond = {m["label"].split(",")[0]: bool(m["beyond_floor_b"]) for _, m in planned.iterrows()}
    text, signals = [], [f"signal_{s}" for s in SIGNALS]
    calm = p[[not beyond[n] for n in p.index]]
    if "Pruning 10%" in p.index:
        m = p.loc["Pruning 10%"]
        lost = m["loss_b_points"]
        if beyond["Pruning 10%"] and lost > 0 and len(calm):
            hidden = sum(m[s] <= calm[s].max() for s in signals)
            text.append(f"10% pruning lost {lost:.1f} points, more than the noise floor. On {hidden} of the {len(signals)} signals it stood out no more than a model whose change is within the floor"
                        + (", so those signals missed the loss." if hidden else "."))
        else:
            text.append(f"10% pruning lost {lost:.1f} points, " + ("beyond" if beyond["Pruning 10%"] else "within") + " the noise floor.")
    if {"4 bits", "Noise 0.3"} <= set(p.index):
        a, b = p.loc["4 bits"], p.loc["Noise 0.3"]
        near = [SIGNALS[s[7:]].lower() for s in signals if min(a[s], b[s]) > 0 and max(a[s], b[s]) <= 1.15 * min(a[s], b[s])]
        text.append(f"4 bits and noise 0.3 lost {a['loss_b_points']:.1f} and {b['loss_b_points']:.1f} points (draw 0). They have similar values (within 15%) on {len(near)} of the {len(signals)} signals"
                    + (f": {join(near)}." if near else "."))
    return " ".join(text)


SCHEMATIC_CAPTION = ("<b>Schematic, synthetic slice, not a patient scan.</b> The detector rebuilds a scan as if it were healthy, compares the two, and flags pixels whose difference is above a threshold. "
                     "All four pictures are drawn by hand to show the idea; the red specks on the rim stand for false alarms. The model was not run, so this says nothing about how well it works.")


def study_tag(models, again):
    n = models[models["size"] == "all"]["set"].value_counts()
    first = f"Reproduction of the original study's {n.get('planned', 0)} planned models, not a new confirmation" if again else f"Confirmatory for the {n.get('planned', 0)} planned models"
    return first + (f"; exploratory for the {n['extension']} extension models" if n.get("extension", 0) else "")


def captions(cfg, models, points, verdict, stage2, stage3):
    """(file, title, tag, text) of each figure. Every number comes from the results that were drawn."""
    g, again = everything(models), is_reproduction(stage3)
    base = models[models["model"] == "undamaged_seed0"].set_index("size")
    floor = {s: g[f"floor_{s}"].iloc[0] for s in "ab"}
    study = study_tag(models, again)

    runs = sum((stage2 / f"undamaged_seed{s}" / "lesions.csv").exists() for s in [cfg["seeds"]["inference"][0], *cfg["stage2"]["undamaged_extra_seeds"]])
    lost, more = (level_list(g, g["beyond_floor_b"] & (sign * g["change_b"] > 0)) for sign in (-1, 1))
    draws = [f"{label(kind, level).split(',')[0].lower()} has {len(d)}" for (kind, level), d in g.groupby(["damage", "level"], sort=False) if len(d) > 1]
    two = (f"Change in the share of the {base.loc['all', 'lesions']} lesions found, compared with the undamaged model. Bars are 95% intervals, resampling whole patients. The grey band is the noise floor: the largest difference "
           f"between {runs} undamaged runs ({floor['a']:.1f} points for policy a, {floor['b']:.1f} for policy b). A change counts only if it is larger than the floor and its interval leaves out zero. The small percentages give the share found. "
           + (f"Under policy (b), fewer lesions were found, beyond the noise floor, at these levels: {lost}." if lost else "Under policy (b), no model found fewer lesions beyond the noise floor.")
           + (f" More were found, beyond the noise floor, at: {more}." if more else "")
           + (f" Each level has one random draw, except that {join(draws)}." if draws else ""))

    p50, false = false_finds(models)
    scans = pd.read_csv(stage2 / "undamaged_seed0" / "summary_false_alarms.csv").query("cohort == 'healthy_test'")["slices"].iloc[0]
    three = f"Policy (a). Black: lesions found. Red: healthy brain flagged by mistake on {scans:.0f} healthy scans. "
    if false:
        three += f"At 50% pruning the model \"finds\" {p50['found_a']:.0f}% of lesions, but it also flags {p50['healthy_flagged_a']:.0f}% of healthy brain, so the finds are not real detection. "
    elif p50 is not None:
        three += f"At 50% pruning the model found {p50['found_a']:.0f}% of lesions and flagged {p50['healthy_flagged_a']:.0f}% of healthy brain. "
    three += "Lines join the averages of each level and only guide the eye. Bars are 95% intervals of the change; many are smaller than the marker."

    pair = matched_pair(models)
    four = "Each point is one damaged model, after recalibration. "
    if pair:
        a, b = pair
        four += (f"{a['label']} and {b['label'].lower()} change the weights by almost the same amount ({a['weight_change']:.1f}% and {b['weight_change']:.1f}%), yet they find {a['found_b']:.1f}% and {b['found_b']:.1f}% of lesions "
                 f"(undamaged: {base.loc['all', 'found_b']:.1f}%). The first change is within the noise floor, the second beyond it. ")
    else:
        four += ("No two models of different damage kinds with nearly the same weight change (within 1 point) differ clearly here: that would be one within the noise floor and one that lost over 10 points more. ")
    four += "Bars are 95% intervals."

    names, (small, large) = list(SIZES), cfg["metrics"]["size_bin_edges"]
    size_floor = models[models["damage"] != "none"].groupby("size")["floor_b"].first()
    five = ("Policy (b). Bars are 95% intervals of the share itself. <b>There are " + join(f"{base.loc[s, 'lesions']} {s}" for s in names) + " lesions</b>; the fewer there are, the wider the intervals. Their noise floors are "
            + join(f"{size_floor[s]:.1f} ({s})" for s in names) + f" points. Differences between sizes were not tested. Sizes at 128 x 128 pixels: small under {small}, medium {small} to {large - 1}, large {large} or more. "
            "Lines join the averages of each level and only guide the eye.")

    met = {a: f"{int(v['succeeds'].astype(bool).sum())} of {len(v)}" for a, v in verdict.items()}
    chance = {a: int((~pd.read_csv(stage3 / f / "models.csv")["above_chance"].astype(bool)).sum()) for a, f in (("primary", "canary_primary"), ("extended", "canary_extension"))}
    six = f"Each point is one damaged model (top) or one damage level (bottom). In the primary analysis {met['primary']} signals met the success rule, in the extended analysis {met['extended']}. "
    if not again:
        six += "The main rules were fixed before any damaged model ran; some details of the calculation were written down after the losses were known. "
    if any(chance.values()):
        six += (f"Models that find no more lesions than chance ({chance['primary']} in the primary, {chance['extended']} in the extended analysis" + ("; grey zone" if chance_zone(stage3) is not None else "")
                + ") can account for much of a correlation. ")
    noise = {a: v["within_noise"].dropna() for a, v in verdict.items()}
    if all(len(v) for v in noise.values()):
        six += "Among the noise levels alone, the correlations were " + " and ".join(f"{v.min():.2f} to {v.max():.2f} in the {a} analysis" for a, v in noise.items()) + ". "
    six += f"<b>*Exploratory and post hoc:</b> {label_notes(models, points)} In the bottom row, a level with several draws is shown as their average."
    if (stage3 / "canary_primary_correction" / "verdict.csv").exists():
        six += " The intervals of the primary row are the corrected ones (DECISIONS.md, entries 15 to 17)."
    six_tag = ("Reproduction of the original analyses, not a new confirmation" if again else "Primary row: confirmatory. Extended row: pre-declared after Blocks 1 to 3, not a second confirmation") + ". Starred labels: exploratory and post hoc"
    return [("figure_1_how_it_works", "Figure 1. How the detector works", "Illustration", SCHEMATIC_CAPTION),
            ("figure_2_lesions_found", "Figure 2. Lesions found at each damage level", study, two),
            ("figure_3_found_and_false_alarms", "Figure 3. Lesions found and false alarms, with the old threshold", study, three),
            ("figure_4_weight_change_and_loss", "Figure 4. Size of the weight change and detection lost", "Exploratory: a description, with no test behind it", four),
            ("figure_5_lesion_size", "Figure 5. Lesions found by size", study, five),
            ("figure_6_canary_signals", "Figure 6. Healthy-scan signals and detection lost", six_tag, six)]


STYLE = """body{font:16px/1.55 "Segoe UI",system-ui,sans-serif;color:#191919;background:#fff;margin:0}main{max-width:1180px;margin:0 auto;padding:32px 20px 64px}
h1{font-size:28px;line-height:1.2;margin:0 0 8px}h2{font-size:20px;margin:56px 0 4px}p{max-width:78ch;margin:8px 0}.tag{color:#555;font-size:14px;margin:0 0 12px}
img{width:100%;height:auto;display:block;border:1px solid #e6e6e6}.files{font-size:13px;color:#555;overflow-wrap:anywhere}.scroll{overflow-x:auto;margin:12px 0}
table{border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums;white-space:nowrap}th,td{padding:5px 10px;text-align:right;border-bottom:1px solid #e6e6e6}
thead th{text-align:center;border-bottom:1px solid #bdbdbd;font-weight:600}tbody th{text-align:left;font-weight:500}.l{text-align:left}.extension th[scope]{font-style:italic}
.reference,.floor{background:#f3f3f3}@media print{h2{break-before:page}main{padding:0}}"""


def section(name, title, tag, text, out):
    picture = base64.b64encode((out / f"{name}.png").read_bytes()).decode()
    return (f"<section><h2>{title}</h2><p class='tag'>{tag}</p><img src='data:image/png;base64,{picture}' alt='{html.escape(title, quote=True)}'><p>{text}</p>"
            f"<p class='files'>Files: {name}.png, {name}.csv</p></section>")


def add_to_overview(page, sections):
    """The saved page with Figures 7 to 15 put in, or replaced, before the table. Everything else on it stays as it is."""
    table, seventh = "<section><h2>Table 1.", "<section><h2>Figure 7."
    if page.count(table) != 1:
        raise ValueError("overview.html has no single place for the new figures: run without --new-only")
    start = page.index(seventh) if seventh in page else page.index(table)
    return page[:start].replace("<p>Six figures and one table", "<p>Fifteen figures and one table") + "".join(sections) + page[page.index(table):]


def overview(cfg, models, texts, table, floors, out):
    parts = ["<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Figures for review</title>",
             f"<style>{STYLE}</style></head><body><main><h1>Brain MRI diffusion robustness: figures for review</h1>",
             "<p>Fifteen figures and one table, drawn from the saved results. No model was run and no analysis was repeated to make them. "
             f"<b>Policy (a)</b> keeps the threshold of the undamaged model; <b>policy (b)</b> resets it on {cfg['stage1']['n_calibration']} healthy scans. A lesion counts as found if at least 10% of its pixels are flagged.</p>"]
    lesions = models[models["size"] == "all"]["lesions"].iloc[0]
    parts += [section(*t, out) for t in texts]
    parts.append(f"<section><h2>Table 1. All {len(table) - 1} damaged models</h2><p class='tag'>{texts[1][2]}{' (in italics)' if 'extension' in set(table['set']) else ''}</p>" + table_html(table, floors)
                 + "<p><b>Bold</b> = beyond the noise floor: larger than the floor, with a 95% interval that leaves out zero. In the \"found\" columns, bold refers to the change from the undamaged model. "
                 f"Flips are the share of the {lesions} lesions whose decision changed: lost = found before and missed now; gained = the reverse. A minus sign in the loss column means more lesions were found. "
                 "No bold is used for healthy brain flagged; the floor there is for policy (a).</p><p class='files'>File: table_all_models.csv</p></section></main></body></html>")
    (out / "overview.html").write_text("".join(parts), encoding="utf-8")


def draw_new(models, x, out):
    figure_7(STAGE2, models, out)
    figure_8(STAGE2, models, x, out)
    figure_9(STAGE3, models, out)
    figure_10(models, out)
    figure_11(STAGE2, models, x, out)
    figure_12(STAGE2, models, x, out)
    figure_13(STAGE2, models, out)
    figure_14(STAGE2, out)
    figure_15(STAGE2, models, x, out)
    return new_captions(models, STAGE2, STAGE3)


def main(out=None, new_only=False):
    cfg, out = load_config(), out or STAGE3 / "figures"
    if new_only and not (out / "overview.html").exists():
        raise SystemExit(f"no overview.html in {out}: run once without --new-only")
    out.mkdir(parents=True, exist_ok=True)
    models = load_models(STAGE2, planned_names(cfg))
    x = places(models)
    if new_only:
        page = (out / "overview.html").read_bytes().decode("utf-8")
        (out / "overview.html").write_bytes(add_to_overview(page, [section(*t, out) for t in draw_new(models, x, out)]).encode("utf-8"))
        print(f"Figures 7 to 15 and overview.html written in {out}")
        return
    figure_1(out)
    figure_2(models, x, out)
    figure_3(models, x, out)
    figure_4(models, out)
    figure_5(models, x, out)
    points, verdict = figure_6(STAGE3, out)
    texts = captions(cfg, models, points, verdict, STAGE2, STAGE3) + draw_new(models, x, out)
    floors = 100 * pd.read_csv(STAGE2 / "endpoint_floor.csv").query("size == 'all'").set_index(["endpoint", "policy"])["floor"]
    overview(cfg, models, texts, model_table(models, out), floors, out)
    print(f"{len(list(out.iterdir()))} files in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_results_option(parser)
    parser.add_argument("--new-only", action="store_true", help="draw Figures 7 to 15 and add them to the existing overview.html; Figures 1 to 6 and the table are not touched")
    args = parser.parse_args()
    STAGE2, STAGE3 = args.results / "stage2", args.results / "stage3"
    main(new_only=args.new_only)
