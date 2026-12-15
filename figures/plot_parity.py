"""Parity matrix figure from results/parity/parity_matrix.csv (reads no data).

    out/parity_matrix.pdf   concepts (grouped by category) x datasets, two columns per
                            dataset: L = concept loading, G = per-stay grid; a dot marks a
                            loading pair whose rows differ within the tolerance, and the
                            last panel ends with the number of passed tests per column

    python -m figures.plot_parity
    python -m figures.plot_parity --csv results/parity/parity_matrix_added.csv \
        --name parity_matrix_added      (the concepts added beyond ricu, same layout)
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

from figures import style  # noqa: E402
from figures.make_parity import OUT as PARITY_FILE  # noqa: E402
from figures.make_parity import ROOT  # noqa: E402

SOURCE_ORDER = ["mimic", "miiv", "miiv@3.1", "eicu", "hirid", "aumc", "sic", "mimic_demo",
                "miiv_demo", "eicu_demo"]
CATEGORY_ORDER = ["vitals", "blood gas", "chemistry", "hematology", "respiratory", "neurological",
                  "medications", "output", "microbiology", "demographics", "outcome"]
STATES = {
    "pass": {"color": style.STATE_COLOURS["pass"], "alpha": 0.8, "label": "pass"},
    "fail": {"color": style.STATE_COLOURS["fail"], "label": "fail (×)"},
    "no_source_data": {"color": style.STATE_COLOURS["no_source_data"], "hatch": "//////",
                       "label": "no data available (both tools empty)"},
    "skipped": {"color": style.STATE_COLOURS["skipped"], "label": "skipped (other reason)"},
    "not_run": {"color": "white", "edge": style.RULE, "label": "not part of this test"},
    "not_defined": {"color": style.STATE_COLOURS["not_defined"], "label": "not defined for the dataset"},
}
SHORT = {"mimic": "MIMIC-III", "miiv": "MIMIC-IV 2.2", "miiv@3.1": "MIMIC-IV 3.1", "eicu": "eICU",
         "hirid": "HiRID", "aumc": "AUMCdb", "sic": "SICdb", "mimic_demo": "MIMIC-III demo",
         "miiv_demo": "MIMIC-IV demo", "eicu_demo": "eICU demo"}
INK, MUTED = style.INK, style.MUTED


def read(path: Path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def sub_state(row: dict, test: str) -> str:
    if row["outcome"] == "not_defined":
        return "not_defined"
    v = row[test]
    return "not_run" if v in ("not_tested", "not_available") else v


def layout_rows(rows: list[dict]) -> list[tuple[str, str]]:
    """[(kind, name)]: ("cat", category) header lines and ("concept", name) lines."""
    cat = {r["concept"]: r["category"] or "other" for r in rows}
    order = CATEGORY_ORDER + sorted(set(cat.values()) - set(CATEGORY_ORDER))
    lines = []
    for c in order:
        concepts = sorted(k for k, v in cat.items() if v == c)
        if concepts:
            lines.append(("cat", c))
            lines += [("concept", k) for k in concepts]
    return lines


def split(lines: list, parts: int) -> list[list]:
    """Cut at category headers, close to equal length."""
    starts = [i for i, (kind, _) in enumerate(lines) if kind == "cat"]
    cuts, out, prev = [], [], 0
    for p in range(1, parts):
        target = len(lines) * p / parts
        cuts.append(min(starts, key=lambda i: abs(i - target)))
    for c in sorted(set(cuts)) + [len(lines)]:
        if c > prev:
            out.append(lines[prev:c])
        prev = c
    return out


def draw_block(ax, block, cells, sources, x_of, passed: Counter | None = None) -> None:
    """One panel; with *passed* ({(source, test): n}) it ends with the count line."""
    for y, (kind, name) in enumerate(block):
        if kind == "cat":
            ax.text(-0.6, y + 0.6, name.replace("_", " ").capitalize(), ha="right", va="center",
                    fontsize=5, fontweight="bold", color=INK)
            continue
        ax.text(-0.6, y + 0.5, name, ha="right", va="center", fontsize=4.5, color=INK,
                family="monospace")
        for s in sources:
            row = cells.get((name, s))
            for k, test in enumerate(("load", "grid")):
                state = sub_state(row, test) if row else "not_defined"
                spec = STATES[state]
                ax.add_patch(Rectangle(
                    (x_of[s] + k + 0.06, y + 0.08), 0.88, 0.84, facecolor=spec["color"],
                    alpha=spec.get("alpha", 1.0), edgecolor=spec.get("edge", "none"),
                    linewidth=0.3, hatch=spec.get("hatch"), zorder=2))
                if state == "fail":
                    ax.text(x_of[s] + k + 0.5, y + 0.5, "×", ha="center", va="center",
                            fontsize=5, color="white", zorder=3)
                if test == "load" and row and row.get("load_rows") == "differ":
                    ax.plot(x_of[s] + 0.5, y + 0.5, marker="o", markersize=1.3, color=INK,
                            markeredgewidth=0, zorder=3)
    for s in sources:
        ax.text(x_of[s] + 1, -0.6, SHORT.get(s, s), rotation=60, ha="left", va="bottom",
                fontsize=5, rotation_mode="anchor")
        for k, lab in enumerate("LG"):
            ax.text(x_of[s] + k + 0.5, len(block) + 0.2, lab, ha="center", va="top",
                    fontsize=4, color=MUTED)
    if passed:
        ax.text(-0.6, len(block) + 1.6, "passed", ha="right", va="top", fontsize=4.5, color=INK)
        for s in sources:
            for k, test in enumerate(("load", "grid")):
                ax.text(x_of[s] + k + 0.5, len(block) + 1.3, str(passed[s, test]), rotation=90,
                        ha="center", va="top", fontsize=4, color=INK)
    ax.set_xlim(-0.2, max(x_of.values()) + 2.2)
    ax.set_axis_off()


def plot(rows: list[dict], path: Path, parts: int = 2) -> None:
    sources = [s for s in SOURCE_ORDER if any(r["source"] == s for r in rows)]
    sources += sorted({r["source"] for r in rows} - set(sources))
    x_of, x = {}, 0.0
    for i, s in enumerate(sources):
        if i and s.endswith("_demo") and not sources[i - 1].endswith("_demo"):
            x += 0.8  # gap between full datasets and demos
        x_of[s] = x
        x += 2.3
    cells = {(r["concept"], r["source"]): r for r in rows}
    blocks = split(layout_rows(rows), parts)
    n_lines = max(len(b) for b in blocks) + 3
    fig, axes = plt.subplots(1, len(blocks), squeeze=False,
                             figsize=(style.DOUBLE_COLUMN_IN, 0.075 * n_lines + 1.3))
    fig.subplots_adjust(left=0.09, right=0.99, top=0.88, bottom=0.08, wspace=0.3)
    passed = Counter((r["source"], t) for r in rows for t in ("load", "grid") if r[t] == "pass")
    for i, (ax, block) in enumerate(zip(axes[0], blocks)):
        draw_block(ax, block, cells, sources, x_of, passed if i == len(blocks) - 1 else None)
        ax.set_ylim(n_lines + 0.4, -0.2)  # same row height in every panel

    counts = Counter(r["outcome"] for r in rows)
    used = {sub_state(r, t) for r in rows for t in ("load", "grid")}
    handles = [Patch(facecolor=v["color"], alpha=v.get("alpha", 1.0), hatch=v.get("hatch"),
                     edgecolor=v.get("edge", "none"), linewidth=0.3, label=v["label"])
               for k, v in STATES.items() if k in used]
    if any(r.get("load_rows") == "differ" for r in rows):
        handles.append(Line2D([], [], marker="o", markersize=2.5, linestyle="none",
                              markerfacecolor=INK, markeredgewidth=0,
                              label="rows differ within the tolerance (L)"))
    fig.legend(handles=handles, loc="lower center", ncol=3, frameon=False, fontsize=5,
               bbox_to_anchor=(0.5, -0.01))
    n_concepts = len({r["concept"] for r in rows})
    names = {"pass": "pass", "fail": "fail", "no_source_data": "no data available",
             "skipped": "skipped", "not_defined": "not defined"}
    summary = ", ".join(f"{counts[k]} {v}" for k, v in names.items() if counts[k])
    fig.text(0.5, -0.04, f"{n_concepts} concepts x {len(sources)} datasets; concept-dataset "
             f"pairs: {summary} (pass: a test passed and none failed). L: concept loading; "
             "G: per-stay grid (1 h, clipped to the stay).", ha="center", va="top",
             fontsize=4.5, color=MUTED)
    fig.savefig(path, dpi=200, metadata=style.metadata(path))
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--csv", type=Path, default=PARITY_FILE)
    parser.add_argument("--out-dir", type=Path, default=ROOT / "out")
    parser.add_argument("--fmt", default="pdf")
    parser.add_argument("--name", default="parity_matrix", help="output file name without suffix")
    args = parser.parse_args()
    if not args.csv.exists():
        print(f"plot_parity: no {args.csv.name}, nothing to plot (run figures.make_parity)")
        return
    style.apply()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir / f"{args.name}.{args.fmt}"
    plot(read(args.csv), out)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
