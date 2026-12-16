"""Test concept coverage, dataset and residual tables with synthetic fixtures."""

import csv
import json
import re

import pytest

from tables import make_coverage as mc
from tables import supplement as sp

ROOT = mc.ROOT


def _concepts() -> dict:
    """A fixture dictionary with source items and nested recursive concepts."""
    items = [{"table": "t", "ids": 1}]
    return {
        "vitals.json": {
            "hr": {"category": "vitals", "description": "heart rate", "unit": ["bpm", "/min"],
                   "omop": {"concept_id": 1, "match": "exact"},
                   "sources": {"mimic": items, "mimic_demo": items, "hirid": items}},
            "temp": {"category": "vitals", "description": "temp. in °C", "unit": "C",
                     "omop": {"concept_id": 2, "match": "broader"},
                     "sources": {"eicu": items, "eicu_demo": [{"table": "other"}]}},
        },
        "outcome.json": {
            "score": {"category": "outcome", "description": "a score", "class": "rec_cncpt",
                      "concepts": ["hr", "inner"], "omop": {"match": "none"}},
            "inner": {"category": "outcome", "description": "one input", "class": "rec_cncpt",
                      "concepts": "temp", "target": "id_tbl"},
            "sex": {"category": "demographics", "description": "sex", "class": "fct_cncpt",
                    "levels": ["Female", "Male"], "sources": {"aumc": items}},
        },
    }


@pytest.fixture
def pricu_tree(tmp_path):
    cfg = tmp_path / "pricu" / "src" / "pricu" / "config"
    (cfg / "concept_dict").mkdir(parents=True)
    for name, content in _concepts().items():
        (cfg / "concept_dict" / name).write_text(json.dumps(content))
    (cfg / "data_sources").mkdir()
    for name, url in (("mimic", "https://physionet.org/files/mimiciii/1.4"),
                      ("aumc", None)):
        entry = {"name": name, "tables": {}}
        if url:
            entry["url"] = url
        (cfg / "data_sources" / f"{name}.json").write_text(json.dumps([entry]))
    (tmp_path / "pricu" / "src" / "pricu" / "__init__.py").write_text('__version__ = "9.9.9"\n')
    return tmp_path / "pricu"


def _datasets(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=sp.DATASET_FIELDS)
        w.writeheader()
        for source, version in rows:
            w.writerow({k: "" for k in sp.DATASET_FIELDS} | {"source": source, "version": version,
                                                             "dataset": source, "doi": "10.1/x"})
    return path


def test_coverage_rows(pricu_tree):
    concepts = mc.load_dict(pricu_tree / "src/pricu/config/concept_dict")
    rows = {r["concept"]: r for r in mc.coverage_rows(concepts)}
    assert rows["hr"]["mimic"] == "items" and rows["hr"]["eicu"] == ""
    assert rows["hr"]["unit"] == "bpm | /min" and rows["hr"]["recursive"] == 0
    # A recursive concept is derived wherever any input resolves to items.
    assert rows["inner"]["eicu"] == "derived" and rows["inner"]["mimic"] == ""
    assert rows["score"]["mimic"] == "derived" and rows["score"]["eicu"] == "derived"
    assert rows["score"]["aumc"] == "" and rows["score"]["components"] == "hr inner"
    assert rows["inner"]["type"] == "derived, static" and rows["sex"]["type"] == "factor"
    assert rows["sex"]["levels"] == "Female | Male"
    assert rows["score"]["omop_match"] == "none" and rows["score"]["omop_concept_id"] == ""
    order = [r["concept"] for r in mc.coverage_rows(concepts)]
    assert order.index("temp") < order.index("sex") < order.index("score")  # category order


def test_summary_and_demo_differences(pricu_tree):
    concepts = mc.load_dict(pricu_tree / "src/pricu/config/concept_dict")
    summary = {(s, k): n for s, k, n in mc.summary_rows(mc.coverage_rows(concepts))}
    assert summary[("total", "concepts")] == 5
    assert summary[("total", "categories")] == 3
    assert summary[("total", "recursive")] == 2
    assert summary[("source_items", "mimic")] == 1 and summary[("source_derived", "mimic")] == 1
    assert summary[("omop_match", "missing")] == 2
    assert mc.demo_differences(concepts) == [("temp", "eicu_demo")]


def test_cycles_and_unknown_components_fail():
    with pytest.raises(SystemExit, match="cycle"):
        mc.leaf_inputs("a", {"a": {"concepts": ["b"]}, "b": {"concepts": "a"}})
    with pytest.raises(SystemExit, match="unknown component"):
        mc.leaf_inputs("a", {"a": {"concepts": ["zz"]}})


def test_make_coverage_writes_results(pricu_tree, tmp_path, monkeypatch, capsys):
    out = tmp_path / "out"
    monkeypatch.setattr(mc, "DATASETS", _datasets(tmp_path / "d.csv", [("mimic", "1.4"),
                                                                       ("aumc", "1.0.2")]))
    monkeypatch.setattr("sys.argv", ["make_coverage", "--pricu", str(pricu_tree),
                                     "--out-dir", str(out)])
    mc.main()
    with open(out / "concept_coverage.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == mc.FIELDS and len(rows) == 5
    prov = json.loads((out / "provenance.json").read_text())
    assert prov["pricu_version"] == "9.9.9" and len(prov["concept_dict_sha256"]) == 64
    assert prov["demo_items_differ"] == ["temp (eicu_demo)"]
    assert str(tmp_path) not in (out / "provenance.json").read_text()
    assert "agrees with the configured download URLs" in capsys.readouterr().out
    monkeypatch.setattr(mc, "DATASETS", _datasets(tmp_path / "d.csv", [("mimic", "1.3"),
                                                                       ("aumc", "1.0.2")]))
    with pytest.raises(SystemExit, match="config url says 1.4"):
        mc.main()


def test_check_datasets(pricu_tree, tmp_path):
    sources = pricu_tree / "src/pricu/config/data_sources"
    ok = _datasets(tmp_path / "ok.csv", [("mimic", "1.4"), ("aumc", "1.0.2")])
    assert mc.check_datasets(sources, ok) == []  # Skip the aumc version check without a url.
    bad = _datasets(tmp_path / "bad.csv", [("mimic", "1.3"), ("hirid", "1.1.1")])
    problems = mc.check_datasets(sources, bad)
    assert any("mimic: config url says 1.4" in p for p in problems)
    assert any("aumc: configured but not" in p for p in problems)
    assert any("hirid: in bad.csv but not configured" in p for p in problems)


def test_check_datasets_with_versions(pricu_tree, tmp_path):
    """Check separate version files in a shared dataset directory."""
    sources = pricu_tree / "src/pricu/config/data_sources"
    (sources / "miiv").mkdir()
    url = "https://physionet.org/files/mimiciv/"
    (sources / "miiv" / "miiv.json").write_text(json.dumps({"name": "miiv", "url": url + "2.2"}))
    for v in ("2.2", "3.1"):
        (sources / "miiv" / f"v{v.replace('.', '_')}.json").write_text(
            json.dumps({"version": v, "url": url + v}))
    assert mc.url_versions(sources)["miiv"] == {"2.2", "3.1"}
    assert mc.url_versions(sources)["aumc"] is None
    rows = [("mimic", "1.4"), ("aumc", "1.0.2"), ("miiv", "2.2")]
    assert mc.check_datasets(sources, _datasets(tmp_path / "a.csv", rows + [("miiv", "3.1")])) == []
    problems = mc.check_datasets(sources, _datasets(tmp_path / "b.csv", rows + [("miiv", "2.0")]))
    assert problems == ["miiv: config urls say 2.2, 3.1, b.csv says 2.0",
                        "miiv: version 3.1 configured but not in b.csv"]


def test_coverage_latex(pricu_tree):
    concepts = mc.load_dict(pricu_tree / "src/pricu/config/concept_dict")
    rows = [{k: str(v) for k, v in r.items()} for r in mc.coverage_rows(concepts)]
    text = sp.coverage_table(rows)
    assert text.startswith(r"\providecommand{\PENDING}")
    assert r"\begin{longtable}" in text and r"\end{longtable}" in text
    hr = next(line for line in text.splitlines() if line.startswith(r"\texttt{hr}"))
    assert hr.count("&") == 10 and "bpm" in hr and "/min" not in hr  # first spelling only
    cells = hr.removesuffix(r" \\").split(" & ")
    assert cells[5:] == [r"$\bullet$", "", "", r"$\bullet$", "", ""]
    temp = next(line for line in text.splitlines() if line.startswith(r"\texttt{temp}"))
    assert r"\textdegree{}" in temp and "2$^b$" in temp
    score = next(line for line in text.splitlines() if line.startswith(r"\texttt{score}"))
    assert " & yes & -- & " in score
    assert r"\textbf{Outcome}" in text and r"\textbf{Vitals}" in text
    assert "Each demo maps the same concepts as its full dataset." in text
    rows[[r["concept"] for r in rows].index("hr")]["mimic_demo"] = ""
    assert "except hr (MIMIC-III demo)." in sp.coverage_table(rows)
    summary = sp.coverage_summary_table(rows)
    assert "5 concepts in 3 categories, 2 of them recursive" in summary
    assert "MIMIC-III & 1 & 1" in summary


def test_residuals_latex():
    rows = [
        {"id": "a", "public": "1", "category": "numeric", "residual": "x_y in `fn_a`.",
         "concepts": "`mews`", "sources": "mimic miiv", "size": "2 values; PENDING: stock run",
         "status": "accepted", "evidence": ""},
        {"id": "b", "public": "1", "category": "ricu_patched", "residual": "100% sure",
         "concepts": "all", "sources": "all", "size": "", "status": "patched", "evidence": ""},
        {"id": "c", "public": "0", "category": "design", "residual": "hidden row",
         "concepts": "", "sources": "hirid", "size": "", "status": "fixed", "evidence": ""},
    ]
    text = sp.residuals_table(rows)
    assert r"x\_y in \texttt{fn\_a}." in text and r"100\% sure" in text
    assert r"2 values; \PENDING{stock run}" in text and r"\providecommand{\PENDING}" in text
    assert "MIMIC-III, MIMIC-IV" in text and "hidden row" not in text
    assert text.index("ricu bug, patched") < text.index("Accepted floating-point")
    with pytest.raises(ValueError, match="unknown residual categories"):
        sp.residuals_table([rows[0] | {"category": "other"}])


def test_datasets_latex():
    rows = [{k: "" for k in sp.DATASET_FIELDS} | {"source": s, "dataset": s, "version": v,
                                                   "doi": "10.13026/a_b"}
            for s, v in (("eicu_demo", "2.0.1"), ("mimic", "1.4"))]
    text = sp.datasets_table(rows)
    assert text.index("MIMIC-III") < text.index("eICU demo")
    assert r"\texttt{10.13026/a\_b}" in text


def test_rich_and_comments(tmp_path):
    assert sp.rich("PENDING: n") == r"\PENDING{n}"
    assert sp.rich("a `b` c") == r"a \texttt{b} c"
    path = tmp_path / "r.csv"
    path.write_text("# comment line\nid,public\nx,1\n")
    assert sp.read_csv(path, ["id", "public"]) == [{"id": "x", "public": "1"}]
    with pytest.raises(ValueError, match="header"):
        sp.read_csv(path, ["id"])


# --- the committed inputs --------------------------------------------------------------


def test_committed_datasets_csv():
    rows = sp.read_csv(sp.DATASETS, sp.DATASET_FIELDS)
    assert {r["source"] for r in rows} == set(sp.SOURCE_LABELS)
    for r in rows:
        assert re.fullmatch(r"10\.\d{4,5}/[\w.-]+", r["doi"]), r["source"]
        assert r["version"] and r["access"] and r["licence"] and r["verified_on"]


def test_committed_residuals_csv():
    rows = sp.read_csv(sp.RESIDUALS, sp.RESIDUAL_FIELDS)
    assert len({r["id"] for r in rows}) == len(rows)
    assert {r["category"] for r in rows} <= set(sp.CATEGORIES)
    assert {r["public"] for r in rows} <= {"0", "1"}
    for r in rows:
        for s in r["sources"].split():
            assert s == "all" or s in sp.SOURCE_LABELS, (r["id"], s)
        assert r["residual"] and r["status"]
    sp.residuals_table(rows)


@pytest.mark.skipif(not sp.COVERAGE.exists(), reason="no committed coverage results")
def test_committed_coverage_matches_summary():
    rows = sp.read_csv(sp.COVERAGE, mc.FIELDS)
    with open(sp.COVERAGE.with_name("coverage_summary.csv"), newline="") as f:
        summary = {(r["section"], r["key"]): int(r["count"]) for r in csv.DictReader(f)}
    assert summary[("total", "concepts")] == len(rows)
    for s in mc.SOURCES:
        assert summary[("source_items", s)] == sum(r[s] == "items" for r in rows)
        assert summary[("source_derived", s)] == sum(r[s] == "derived" for r in rows)
    assert all(r[s] in ("items", "derived", "") for r in rows for s in mc.SOURCES)


def test_write_all(tmp_path):
    written = sp.write_all(tmp_path)
    names = {p.name for p in written}
    assert {"datasets.tex", "residuals.tex"} <= names
    for p in written:
        assert p.read_text().startswith(r"\providecommand{\PENDING}")
