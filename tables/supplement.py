"""Supplement tables on concepts, datasets and residuals (LaTeX), from committed files only.

    out/concept_coverage.tex          long table: every concept, its unit, OMOP link and the
                                      datasets that map it (results/coverage/concept_coverage.csv)
    out/concept_coverage_summary.tex  concepts per category and per dataset
    out/datasets.tex                  dataset versions, DOIs and access (tables/datasets.csv)
    out/residuals.tex                 long table of the public residuals (tables/residuals.csv)

The coverage CSV comes from ``python -m tables.make_coverage``; the two other CSVs are
curated by hand. The tables need ``booktabs`` and ``longtable``.

    python -m tables.supplement [--out-dir out]
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COVERAGE = ROOT / "results" / "coverage" / "concept_coverage.csv"
DATASETS = ROOT / "tables" / "datasets.csv"
RESIDUALS = ROOT / "tables" / "residuals.csv"
FULL_SOURCES = ["mimic", "miiv", "eicu", "hirid", "aumc"]
DEMO_SOURCES = ["mimic_demo", "miiv_demo", "eicu_demo"]
SOURCE_LABELS = {"mimic": "MIMIC-III", "miiv": "MIMIC-IV", "eicu": "eICU", "hirid": "HiRID",
                 "aumc": "AmsterdamUMCdb", "mimic_demo": "MIMIC-III demo",
                 "miiv_demo": "MIMIC-IV demo", "eicu_demo": "eICU demo"}
SHORT_LABELS = {"mimic": "III", "miiv": "IV", "eicu": "eICU", "hirid": "HiRID", "aumc": "AUMC"}
MAP_MARK = {"items": r"$\bullet$", "derived": r"$\circ$", "": ""}
MATCH_MARK = {"exact": "", "broader": "$^b$", "related": "$^r$"}
CATEGORIES = {  # key -> label, in table order
    "ricu_patched": "ricu bug, patched in the reference",
    "numeric": "Accepted floating-point or ordering difference",
    "design": "Deliberate design difference",
    "no_reference": "No reference data",
    "pricu_fixed": "pricu bug found by the comparison, fixed before release",
}
RESIDUAL_FIELDS = ["id", "public", "category", "residual", "concepts", "sources", "size",
                   "status", "evidence"]
DATASET_FIELDS = ["source", "dataset", "version", "doi", "access", "licence", "landing_page",
                  "verified_on", "verified"]
SCAFFOLD = "% AI scaffold -- rewrite: generated table text for the author to rewrite; not for submission."


def tex(s: str) -> str:
    """Escape LaTeX specials in plain text."""
    out = []
    for ch in s:
        out.append({"\\": r"\textbackslash{}", "_": r"\_", "%": r"\%", "&": r"\&", "#": r"\#",
                    "$": r"\$", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
                    "^": r"\textasciicircum{}", "°": r"\textdegree{}", "µ": r"\textmu{}"}
                   .get(ch, ch))
    return "".join(out)


def rich(s: str) -> str:
    """Plain text with `code` spans (\\texttt) and a "PENDING: ..." tail (\\PENDING)."""
    pending = ""
    if "PENDING:" in s:
        s, _, rest = s.partition("PENDING:")
        s = s.rstrip().rstrip(";").rstrip()
        pending = r"\PENDING{" + tex(rest.strip()) + "}"
    parts = re.split(r"`([^`]*)`", s)
    text = "".join(tex(p) if i % 2 == 0 else r"\texttt{" + tex(p) + "}"
                   for i, p in enumerate(parts))
    return f"{text}; {pending}" if text and pending else (text or pending)


def read_csv(path: Path, fields: list[str]) -> list[dict]:
    """Rows of a CSV whose header is *fields*; lines starting with '#' are comments."""
    with open(path, newline="") as f:
        rows = list(csv.DictReader(line for line in f if not line.startswith("#")))
    if rows and list(rows[0]) != fields:
        raise ValueError(f"{path.name}: header {list(rows[0])}, expected {fields}")
    return rows


def preamble() -> list[str]:
    return [SCAFFOLD, r"\providecommand{\PENDING}[1]{[PENDING: #1]}"]


# --- concept coverage ------------------------------------------------------------------


def _unit(row: dict) -> str:
    if row["levels"]:
        return ", ".join(row["levels"].split(" | "))
    return row["unit"].split(" | ")[0] if row["unit"] else ""


def _omop(row: dict) -> str:
    if not row["omop_concept_id"]:
        return "--"
    return row["omop_concept_id"] + MATCH_MARK.get(row["omop_match"], f" ({row['omop_match']})")


def coverage_table(rows: list[dict]) -> str:
    cols = ["Concept", "Description", "Unit", "Rec.", "OMOP"] + [SHORT_LABELS[s] for s in FULL_SOURCES]
    n = len(cols)
    head = " & ".join(cols) + r" \\"
    lines = preamble() + [
        r"\begingroup\scriptsize\setlength{\tabcolsep}{3pt}",
        r"\begin{longtable}{lp{3.6cm}p{1.6cm}clccccc}",
        # AI scaffold: caption to be rewritten by the author.
        r"\caption{Concepts of the pricu concept dictionary and the datasets that map them.}"
        r"\label{tab:concept-coverage}\\",
        r"\toprule", head, r"\midrule", r"\endfirsthead",
        rf"\multicolumn{{{n}}}{{l}}{{\emph{{(continued)}}}}\\",
        r"\toprule", head, r"\midrule", r"\endhead",
        r"\bottomrule", r"\endfoot",
    ]
    category = None
    for row in rows:
        if row["category"] != category:
            if category is not None:
                lines.append(r"\addlinespace")
            category = row["category"]
            label = category[:1].upper() + category[1:] if category else "Other"
            lines.append(rf"\multicolumn{{{n}}}{{l}}{{\textbf{{{tex(label)}}}}}\\")
        cells = [r"\texttt{" + tex(row["concept"]) + "}", tex(row["description"]),
                 tex(_unit(row)), "yes" if row["recursive"] == "1" else "", _omop(row)]
        cells += [MAP_MARK[row[s]] for s in FULL_SOURCES]
        lines.append(" & ".join(cells) + r" \\")
    demo_note = demo_sentence(rows)
    lines += [
        r"\end{longtable}",
        r"\par\smallskip\noindent "
        r"$\bullet$: the dictionary has items for the dataset; $\circ$: derived (recursive) "
        r"concept with at least one input mapped in the dataset. "
        r"Rec.: recursive concept, computed from other concepts. Unit: the first of the "
        r"accepted spellings. OMOP: standard concept id; $^b$ broader, $^r$ related concept, "
        r"-- none. III, IV: MIMIC-III, MIMIC-IV; AUMC: AmsterdamUMCdb. " + demo_note,
        r"\endgroup",
        "",
    ]
    return "\n".join(lines)


def demo_sentence(rows: list[dict]) -> str:
    parents = {"mimic_demo": "mimic", "miiv_demo": "miiv", "eicu_demo": "eicu"}
    differ = [f"{r['concept']} ({SOURCE_LABELS[d]})" for r in rows for d, p in parents.items()
              if d in r and r[d] != r[p]]
    if not differ:
        return "Each demo maps the same concepts as its full dataset."
    return "Each demo maps the same concepts as its full dataset, except " + tex(", ".join(differ)) + "."


def coverage_summary_table(rows: list[dict]) -> str:
    cats = Counter(r["category"] for r in rows)
    order = list(dict.fromkeys(r["category"] for r in rows))
    rec = Counter(r["category"] for r in rows if r["recursive"] == "1")
    sources = FULL_SOURCES + [s for s in DEMO_SOURCES if s in rows[0]]
    lines = preamble() + [
        r"\begin{table}[p]",
        r"\centering\footnotesize",
        # AI scaffold: caption to be rewritten by the author.
        rf"\caption{{pricu concept dictionary: {len(rows)} concepts in {len(cats)} categories, "
        rf"{sum(rec.values())} of them recursive.}}",
        r"\label{tab:concept-summary}",
        r"\begin{tabular}{lrr@{\qquad}lrr}",
        r"\toprule",
        r"Category & Concepts & Recursive & Dataset & Items & Derived \\",
        r"\midrule",
    ]
    left = [(c[:1].upper() + c[1:], cats[c], rec[c]) for c in order]
    right = [(SOURCE_LABELS[s], sum(r[s] == "items" for r in rows),
              sum(r[s] == "derived" for r in rows)) for s in sources]
    for i in range(max(len(left), len(right))):
        a = left[i] if i < len(left) else ("", "", "")
        b = right[i] if i < len(right) else ("", "", "")
        lines.append(" & ".join(tex(str(x)) for x in (*a, *b)) + r" \\")
    lines += [
        r"\midrule",
        f"Total & {len(rows)} & {sum(rec.values())} & & & \\\\",
        r"\bottomrule",
        r"\end{tabular}",
        r"\par\smallskip\parbox{\linewidth}{\scriptsize Items: concepts with items for the "
        r"dataset. Derived: recursive concepts with at least one input mapped there.}",
        r"\end{table}",
        "",
    ]
    return "\n".join(lines)


# --- datasets --------------------------------------------------------------------------


def datasets_table(rows: list[dict]) -> str:
    order = {s: i for i, s in enumerate(FULL_SOURCES + DEMO_SOURCES)}
    rows = sorted(rows, key=lambda r: order.get(r["source"], len(order)))
    lines = preamble() + [
        r"\begin{table}[p]",
        r"\centering\footnotesize",
        # AI scaffold: caption to be rewritten by the author.
        r"\caption{Datasets supported by pricu, with the versions used for the validation.}",
        r"\label{tab:datasets}",
        r"\begin{tabular}{lllp{3.4cm}p{3.6cm}}",
        r"\toprule",
        r"Dataset & Version & DOI & Access & Licence \\",
        r"\midrule",
    ]
    for r in rows:
        doi = r"\texttt{" + tex(r["doi"]) + "}"
        label = SOURCE_LABELS.get(r["source"], r["dataset"])
        lines.append(" & ".join([tex(label), tex(r["version"]), doi, tex(r["access"]),
                                 tex(r["licence"])]) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}", ""]
    return "\n".join(lines)


# --- residuals -------------------------------------------------------------------------


def _sources(text: str) -> str:
    if text.strip() == "all":
        return "all"
    return ", ".join(SOURCE_LABELS.get(s, s) for s in text.split())


def residuals_table(rows: list[dict]) -> str:
    unknown = sorted({r["category"] for r in rows} - set(CATEGORIES))
    if unknown:
        raise ValueError(f"unknown residual categories: {unknown}")
    shown = [r for r in rows if r["public"].strip() == "1"]
    head = r"Residual & Concepts & Datasets & Size & Status \\"
    lines = preamble() + [
        r"\begingroup\scriptsize\setlength{\tabcolsep}{3pt}",
        r"\begin{longtable}{p{4.6cm}p{2.6cm}p{2.0cm}p{3.6cm}p{2.2cm}}",
        # AI scaffold: caption to be rewritten by the author.
        r"\caption{Differences between pricu and the ricu reference that remain after validation, "
        r"and how they were handled.}\label{tab:residuals}\\",
        r"\toprule", head, r"\midrule", r"\endfirsthead",
        r"\multicolumn{5}{l}{\emph{(continued)}}\\",
        r"\toprule", head, r"\midrule", r"\endhead",
        r"\bottomrule", r"\endfoot",
    ]
    first = True
    for key, label in CATEGORIES.items():
        group = [r for r in shown if r["category"] == key]
        if not group:
            continue
        if not first:
            lines.append(r"\addlinespace")
        first = False
        lines.append(rf"\multicolumn{{5}}{{l}}{{\textbf{{{tex(label)}}}}}\\")
        for r in group:
            lines.append(" & ".join([rich(r["residual"]), rich(r["concepts"]),
                                     tex(_sources(r["sources"])), rich(r["size"]),
                                     rich(r["status"])]) + r" \\")
    lines += [
        r"\end{longtable}",
        r"\par\smallskip\noindent Reference: CRAN ricu 0.6.3 with the listed ricu bugs "
        r"patched in memory or worked around. Tolerances: at most 0.2\,\% of the values of a "
        r"simple concept or a per-step score may differ beyond the numeric tolerance, 5\,\% "
        r"for other recursive concepts.",
        r"\endgroup",
        "",
    ]
    return "\n".join(lines)


def write_all(out_dir: Path, coverage: Path = COVERAGE, datasets: Path = DATASETS,
              residuals: Path = RESIDUALS) -> list[Path]:
    """Write every table whose input exists; returns the files written."""
    from tables.make_coverage import FIELDS as COVERAGE_FIELDS

    written = []
    jobs = []
    if coverage.exists():
        rows = read_csv(coverage, COVERAGE_FIELDS)
        jobs += [("concept_coverage", coverage_table(rows)),
                 ("concept_coverage_summary", coverage_summary_table(rows))]
    else:
        print(f"make_tables: no {coverage.name} (make coverage), no coverage tables")
    if datasets.exists():
        jobs.append(("datasets", datasets_table(read_csv(datasets, DATASET_FIELDS))))
    if residuals.exists():
        jobs.append(("residuals", residuals_table(read_csv(residuals, RESIDUAL_FIELDS))))
    for name, text in jobs:
        path = out_dir / f"{name}.tex"
        path.write_text(text)
        written.append(path)
    return written


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out-dir", type=Path, default=ROOT / "out")
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for path in write_all(args.out_dir):
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
