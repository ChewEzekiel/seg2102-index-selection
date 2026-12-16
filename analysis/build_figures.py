"""Draw every figure of the paper from the tables in results/tables/. Nothing is measured here.

Reads only the CSV tables written by analysis/build_tables.py (checked against the raw files by
analysis/check_tables.py) and writes each figure to figures/ as PNG and PDF. The scale figure also
reads the baseline totals and the single build-all rounds from results/raw/.

    python analysis/build_figures.py                      # all figures
    python analysis/build_figures.py selection_time       # only these

Methods are told apart by colour, marker and line style together, so the figures stay readable
in grey scale. Error bars are the SD over the rounds (selection time: first to third quartile).
"""

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPO = Path(__file__).resolve().parents[1]
TABLES = REPO / "results/tables"
RAW = REPO / "results/raw"
MIB = 2**20
# fixed order and fixed look: name in the legend, colour, marker, line style
METHODS = {
    "naive_greedy": ("naive greedy", "#257de0", "o", "-"),
    "greedy": ("greedy", "#f47230", "s", "--"),
    "exact": ("exact (CP-SAT)", "#00b894", "^", ":"),
}
MODELS = {"optimistic": "Optimistic model", "harm_aware": "Harm-aware model"}
# scatter figures: open markers of falling size, so methods that chose the same set (the same
# point) show as nested shapes instead of hiding each other
NESTED = [{"markersize": size, "markerfacecolor": "none"} for size in (9, 6.5, 4)]
GREY = "#6b6b6b"
plt.rcParams.update(
    {
        "font.size": 8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#e3e3e3",
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "legend.frameon": False,
        "lines.linewidth": 1.4,
        "lines.markersize": 5,
        "errorbar.capsize": 2,
        "savefig.bbox": "tight",
        "savefig.dpi": 300,
    }
)


def table(name):
    with (TABLES / f"{name}.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def raw(*path):
    with RAW.joinpath(*path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def even(rows):
    """Sets selected with even weights, measured with even weights."""
    return [
        r
        for r in rows
        if r["selected_with_weights"] == "even" and r["reported_weights"] == "even"
    ]


def panels(title, ylabel, xlabel, sharey=True):
    fig, axes = plt.subplots(
        1, 2, figsize=(7.16, 2.9), sharey=sharey, layout="constrained"
    )
    for ax, name in zip(axes, MODELS.values(), strict=True):
        ax.set_title(name)
        ax.set_xlabel(xlabel)
    axes[0].set_ylabel(ylabel)
    fig.suptitle(title)
    return fig, dict(zip(MODELS, axes, strict=True))


def legend_below(fig, ax, ncol):
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncol=ncol)


def references(ax, rows, line=True):
    """Build-all as a line and the A/A band (largest |A/A saving|) as a grey strip."""
    ref = {r["method"]: r for r in rows if not r["model"]}
    aa = float(ref["build_all"]["aa_max_abs_s"])
    ax.axhspan(-aa, aa, color="#d9d9d9", zorder=0, label="A/A band (no real change)")
    if line:
        ax.axhline(
            float(ref["build_all"]["measured_saving_s"]),
            color="black",
            linestyle="-.",
            linewidth=1,
            label="build-all",
        )
    return ref


def saving_vs_budget(design):
    rows = even(table(f"o1_{design}_sf0_1"))
    fig, axes = panels(
        f"{design.upper()}, SF 0.1, even weights: measured saving of the selected set by budget",
        "Measured saving (s)",
        "Memory budget (% of the size of all candidates)",
    )
    for model, ax in axes.items():
        references(ax, rows)
        for shift, (method, (name, colour, marker, line)) in zip(
            (-1.2, 0, 1.2), METHODS.items(), strict=True
        ):
            mine = [r for r in rows if r["model"] == model and r["method"] == method]
            ax.errorbar(
                [int(r["share_pct"]) + shift for r in mine],
                [float(r["measured_saving_s"]) for r in mine],
                yerr=[float(r["measured_sd_s"]) for r in mine],
                color=colour,
                marker=marker,
                linestyle=line,
                label=name,
            )
        ax.set_xticks(sorted({int(r["share_pct"]) for r in rows if r["share_pct"]}))
    legend_below(fig, axes["optimistic"], 5)
    return fig


def saving_vs_memory(design):
    rows = even(table(f"o1_{design}_sf0_1"))
    fig, axes = panels(
        f"{design.upper()}, SF 0.1, even weights: measured saving by memory used",
        "Measured saving (s)",
        "Size of the built indexes (MiB)",
    )
    for model, ax in axes.items():
        ref = references(ax, rows, line=False)
        for k, (method, (name, colour, marker, _)) in enumerate(METHODS.items()):
            mine = [r for r in rows if r["model"] == model and r["method"] == method]
            ax.errorbar(
                [int(r["size_bytes"]) / MIB for r in mine],
                [float(r["measured_saving_s"]) for r in mine],
                yerr=[float(r["measured_sd_s"]) for r in mine],
                color=colour,
                marker=marker,
                **NESTED[k],
                linestyle="none",
                label=name,
            )
        for key, name, marker in (
            ("build_all", "build-all (all candidates)", "*"),
            ("minimize", "minimize set", "D"),
        ):
            if key in ref:
                ax.errorbar(
                    int(ref[key]["size_bytes"]) / MIB,
                    float(ref[key]["measured_saving_s"]),
                    yerr=float(ref[key]["measured_sd_s"]),
                    color="black",
                    marker=marker,
                    markersize=8 if marker == "*" else 5,
                    linestyle="none",
                    label=name,
                )
    legend_below(fig, axes["optimistic"], 4)
    return fig


def predicted_vs_measured(design):
    rows = even(table(f"o1_{design}_sf0_1"))
    fig, axes = panels(
        f"{design.upper()}, SF 0.1, even weights: predicted against measured saving",
        "Measured saving (s)",
        "Predicted saving (s)",
    )
    values = [
        float(r[k])
        for r in rows
        if r["model"]
        for k in ("predicted_saving_s", "measured_saving_s")
    ]
    low, high = min(values + [0]), max(values)
    for model, ax in axes.items():
        ax.plot(
            [low, high],
            [low, high],
            color=GREY,
            linewidth=1,
            label="predicted = measured",
        )
        for k, (method, (name, colour, marker, _)) in enumerate(METHODS.items()):
            mine = [r for r in rows if r["model"] == model and r["method"] == method]
            ax.errorbar(
                [float(r["predicted_saving_s"]) for r in mine],
                [float(r["measured_saving_s"]) for r in mine],
                yerr=[float(r["measured_sd_s"]) for r in mine],
                color=colour,
                marker=marker,
                **NESTED[k],
                linestyle="none",
                label=name,
            )
    legend_below(fig, axes["optimistic"], 4)
    return fig


def insert_throughput():
    rows = table("o2_write_cost")
    groups = list(dict.fromkeys((r["design"], r["sf"]) for r in rows))
    fig, axes = plt.subplots(
        1,
        len(groups),
        figsize=(7.16, 3.1),
        layout="constrained",
        gridspec_kw={
            "width_ratios": [
                sum((r["design"], r["sf"]) == g for r in rows) for g in groups
            ]
        },
    )
    look = {  # kind of configuration: colour, hatch, name in the legend
        "none": ("#bdbdbd", "", "no extra index (first and last)"),
        "set": ("#257de0", "//", "selected set, 50% budget"),
        "all": ("#f47230", "xx", "build-all"),
    }
    for ax, (design, sf) in zip(axes, groups, strict=True):
        mine = [r for r in rows if (r["design"], r["sf"]) == (design, sf)]
        for i, r in enumerate(mine):
            kind = r["configuration"] if r["configuration"] == "all" else "set"
            kind = "none" if r["configuration"].startswith("none") else kind
            colour, hatch, name = look[kind]
            ax.bar(
                i,
                float(r["docs_per_s_mean"]),
                yerr=float(r["docs_per_s_sd"]),
                color=colour,
                hatch=hatch,
                edgecolor="white",
                linewidth=0.5,
                label=name,
                error_kw={"elinewidth": 0.8},
            )
        ax.set_xticks(range(len(mine)))
        ax.set_xticklabels(
            [r["configuration"].replace("_", " ") for r in mine],
            rotation=60,
            ha="right",
        )
        ax.set_title(f"{design.upper()}, SF {sf}")
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("Insert throughput (documents/s)")
    fig.suptitle("Insert throughput with each index configuration built")
    unique = dict(zip(*reversed(axes[0].get_legend_handles_labels()), strict=True))
    fig.legend(
        unique.values(),
        unique.keys(),
        loc="outside lower center",
        ncol=3,
    )
    return fig


def scale_factor():
    rows = even(table("o3_s2_scale"))
    sfs = sorted({float(r["sf"]) for r in rows})
    fig, axes = plt.subplots(1, 3, figsize=(7.16, 2.9), layout="constrained")
    ref = {(float(r["sf"]), r["method"]): r for r in rows if not r["model"]}

    def raw_run(sf, kind, file):
        """Rows of results/raw/[scale/]<kind>/s2_sf<sf>/<file> (SF 0.1 is not under scale/)."""
        return raw(
            *["scale"] * (sf != 0.1), kind, "s2_sf" + f"{sf:g}".replace(".", "_"), file
        )

    axes[0].plot(
        sfs,
        [
            sum(
                float(r["median_s"]) for r in raw_run(sf, "measurement", "baseline.csv")
            )
            for sf in sfs
        ],
        color="black",
        marker="o",
        label="baseline run",
    )
    axes[0].plot(
        sfs,
        [float(ref[sf, "aa_control"]["base_total_s"]) for sf in sfs],
        color="black",
        marker="o",
        markerfacecolor="none",
        linestyle="none",
        label="measured check",
    )  # base total of the measured-check sessions
    axes[0].legend(loc="upper left")
    axes[0].set_title("No extra index")
    axes[0].set_ylabel("Workload time (s)")
    axes[0].set_xscale("log")
    axes[0].set_yscale("log")
    axes[0].set_yticks([10, 20, 50, 100, 200])
    axes[0].set_yticklabels(["10", "20", "50", "100", "200"])

    def percent(r):
        base = float(r["base_total_s"])
        return 100 * float(r["measured_saving_s"]) / base, 100 * float(
            r["measured_sd_s"]
        ) / base

    spread = []  # mean - SD and mean + SD of every selected set: sets the shared y-limits
    for ax, (model, name) in zip(axes[1:], MODELS.items(), strict=True):
        ax.set_title(f"{name}, 50% budget")
        ax.axhline(0, color=GREY, linewidth=0.8)
        for method, (label, colour, marker, line) in METHODS.items():
            mine = {
                float(r["sf"]): r
                for r in rows
                if r["model"] == model and r["method"] == method
            }
            ax.errorbar(
                sfs,
                [percent(mine[sf])[0] for sf in sfs],
                yerr=[percent(mine[sf])[1] for sf in sfs],
                color=colour,
                marker=marker,
                linestyle=line,
                label=label,
            )
            spread += [m - d for m, d in map(percent, mine.values())]
            spread += [m + d for m, d in map(percent, mine.values())]
        ax.set_xscale("log")
    axes[1].set_ylabel("Measured saving (% of workload time)")
    axes[2].sharey(axes[1])
    # y-limits from the selected sets only (always with 0); build-all is outside them at some SF
    low, high = min(spread + [0]), max(spread + [0])
    pad = 0.08 * (high - low)
    axes[1].set_ylim(low - pad, high + pad)
    top, bottom = axes[1].get_ylim()[1], axes[1].get_ylim()[0]
    outside = [
        sf
        for sf in sfs
        if percent(ref[sf, "build_all"])[0] + percent(ref[sf, "build_all"])[1] > top
        or percent(ref[sf, "build_all"])[0] - percent(ref[sf, "build_all"])[1] < bottom
    ]
    # build-all: star and SD bar where inside the limits, else each round as a small open star
    rounds = {
        sf: [
            100 * float(r["saving_even_s"]) / float(r["base_even_s"])
            for r in raw_run(sf, "selection", "configurations.csv")
            if r["label"].startswith("all_r")
        ]
        for sf in outside
    }
    inside = [sf for sf in sfs if sf not in outside]
    for ax in axes[1:]:
        ax.errorbar(
            inside,
            [percent(ref[sf, "build_all"])[0] for sf in inside],
            yerr=[percent(ref[sf, "build_all"])[1] for sf in inside],
            color="black",
            marker="*",
            markersize=7,
            linestyle="none",
            elinewidth=0.8,
            label=f"build-all (SF {', '.join(f'{sf:g}' for sf in outside)}: each round)",
        )
        for sf, values in rounds.items():
            x = (
                sf * 1.12
            )  # a little right of the SF, so the stars do not hide behind other markers
            for n, v in enumerate(values, 1):
                if v <= top:
                    ax.plot(
                        x,
                        v,
                        color="black",
                        marker="*",
                        markersize=6.5,
                        markerfacecolor="white",
                        linestyle="none",
                        zorder=5,
                    )
                else:  # outside the axes: arrow up at the top edge, value as text
                    ax.annotate(
                        "",
                        xy=(x, 1),
                        xytext=(x, 0.955),
                        xycoords=ax.get_xaxis_transform(),
                        arrowprops={
                            "arrowstyle": "-|>",
                            "color": "black",
                            "shrinkA": 0,
                            "shrinkB": 0,
                            "mutation_scale": 7,
                        },
                    )
                    ax.annotate(
                        f"round {n}: {v:.1f}%",
                        xy=(x, 0.978),
                        xycoords=ax.get_xaxis_transform(),
                        xytext=(-4, 0),
                        textcoords="offset points",
                        ha="right",
                        va="center",
                        fontsize=7,
                    )
    for ax in axes:
        ax.set_xlabel("Scale factor")
        ax.set_xticks(sfs)
        ax.set_xticklabels([f"{sf:g}" for sf in sfs])
        ax.minorticks_off()
    fig.suptitle("S2 by scale factor: workload time and measured saving (even weights)")
    legend_below(fig, axes[1], 4)
    return fig


def visible_overhead():
    rows = table("visible_overhead_s2_sf0_1")
    queries = list(dict.fromkeys(r["query"] for r in rows))
    # not the method colours: the two passes of the one measurement series
    passes = {"rising": ("#7b3fa0", "o", "-"), "falling": ("#3d3d3d", "D", "--")}
    # y not shared: q22 stays within about a quarter of the range of q13
    fig, axes = plt.subplots(1, len(queries), figsize=(7.16, 2.9), layout="constrained")
    for ax, query in zip(axes, queries, strict=True):
        ax.set_title(query)
        ax.set_xlabel("Visible indexes on orders (count)")
        ax.axhline(0, color=GREY, linewidth=0.8)
        for name, (colour, marker, line) in passes.items():
            mine = sorted(
                (r for r in rows if (r["query"], r["pass"]) == (query, name)),
                key=lambda r: int(r["visible_indexes"]),
            )
            x = [int(r["visible_indexes"]) for r in mine]
            y = [float(r["slowdown_s"]) for r in mine]
            ax.plot(
                x,
                y,
                color=colour,
                linestyle=line,
                marker=marker,
                markerfacecolor="white",
                label=f"{name} pass",
            )
            above = [r["above_noise"] == "yes" for r in mine]  # filled: above the noise
            ax.plot(
                [xi for xi, a in zip(x, above, strict=True) if a],
                [yi for yi, a in zip(y, above, strict=True) if a],
                color=colour,
                marker=marker,
                linestyle="none",
            )
        ax.set_xticks(sorted({int(r["visible_indexes"]) for r in rows}))
    axes[0].set_ylabel("Slowdown (s)")
    for name, face in (
        ("above noise (filled)", GREY),
        ("within noise (open)", "white"),
    ):
        axes[0].plot(
            [],
            [],
            color=GREY,
            marker="o",
            linestyle="none",
            markerfacecolor=face,
            label=name,
        )
    fig.suptitle(
        "S2, SF 0.1: slowdown of q13 and q22 by number of visible orders indexes they do not use"
    )
    legend_below(fig, axes[0], 4)
    return fig


def selection_time():
    rows = table("selection_time_candidates")
    fig, axes = panels(
        "Selection time by number of candidate indexes (50% budget)",
        "Selection time (ms), median",
        "Number of candidate indexes",
        sharey=True,
    )
    kinds = {
        "real_subset": ("real candidates", True),
        "synthetic": ("synthetic instances", False),
    }
    for model, ax in axes.items():
        for method, (name, colour, marker, line) in METHODS.items():
            for kind, (kind_name, filled) in kinds.items():
                mine = sorted(
                    (
                        r
                        for r in rows
                        if (r["model"], r["method"], r["kind"]) == (model, method, kind)
                    ),
                    key=lambda r: int(r["n_candidates"]),
                )
                median = [float(r["median_ms"]) for r in mine]
                ax.errorbar(
                    [int(r["n_candidates"]) for r in mine],
                    median,
                    yerr=[
                        [
                            m - float(r["q1_ms"])
                            for m, r in zip(median, mine, strict=True)
                        ],
                        [
                            float(r["q3_ms"]) - m
                            for m, r in zip(median, mine, strict=True)
                        ],
                    ],
                    color=colour,
                    marker=marker,
                    linestyle=line,
                    markerfacecolor=colour if filled else "white",
                    label=f"{name}, {kind_name}",
                )
        ax.set_xscale("log")
        ax.set_yscale("log")
        ticks = (4, 8, 17, 25, 50, 100, 200)
        ax.set_xticks(ticks)
        ax.set_xticklabels([str(t) for t in ticks])
        ax.minorticks_off()
    legend_below(fig, axes["optimistic"], 3)
    return fig


FIGURES = {
    "saving_vs_budget_s2": lambda: saving_vs_budget("s2"),
    "saving_vs_budget_s3": lambda: saving_vs_budget("s3"),
    "saving_vs_memory_s2": lambda: saving_vs_memory("s2"),
    "saving_vs_memory_s3": lambda: saving_vs_memory("s3"),
    "predicted_vs_measured_s2": lambda: predicted_vs_measured("s2"),
    "predicted_vs_measured_s3": lambda: predicted_vs_measured("s3"),
    "insert_throughput": insert_throughput,
    "scale_factor_s2": scale_factor,
    "visible_overhead_s2": visible_overhead,
    "selection_time": selection_time,
}


def main():
    global TABLES
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("figures", nargs="*", help=f"default: all of {', '.join(FIGURES)}")
    ap.add_argument("--tables", default=str(TABLES))
    ap.add_argument("--out", default=str(REPO / "figures"))
    args = ap.parse_args()
    TABLES = Path(args.tables)
    out = Path(args.out).resolve()
    if REPO / "results/raw" in (out, *out.parents):
        raise SystemExit("figures are never written under results/raw")
    out.mkdir(parents=True, exist_ok=True)
    for name in args.figures or FIGURES:
        fig = FIGURES[name]()
        fig.savefig(out / f"{name}.png")
        # no creation date in the PDF: the same tables give the same bytes
        fig.savefig(out / f"{name}.pdf", metadata={"CreationDate": None})
        plt.close(fig)
        print(f"{name}.png, {name}.pdf")


if __name__ == "__main__":
    main()
