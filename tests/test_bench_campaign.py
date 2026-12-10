"""bench/run_campaign.py without data: job list, resume rule, lane lock, raw mirror."""

import json
import os
from pathlib import Path

import pytest

from bench import run_campaign as rc

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config" / "bench.json").read_text())
WORKLOADS = {
    "import": {"stage": "import"},
    "load_hr": {"stage": "load"},
    "load_leaf20": {"stage": "load"},
    "load_sofa": {"stage": "load"},
    "grid": {"stage": "grid"},
}


def test_plan_counts_per_source():
    jobs = rc.plan_jobs(CFG, WORKLOADS, ["mimic"])
    by = {}
    for j in jobs:
        by.setdefault((j.tool, j.variant), []).append(j)
    # pricu: import 2 settings x 3; 4 load/grid workloads x 2 settings x 3; w4 on 2 workloads x 3
    assert len(by[("pricu", None)]) == 6 + 24 + 6
    # ricu import: stock, at both thread settings
    assert {(j.workload, j.threads) for j in by[("ricu", "stock")] if j.stage == "import"} == {
        ("import", 8),
        ("import", 1),
    }
    # ricu patched: 4 workloads x 2 settings x 3 repeats; stock: 4 workloads at 8 threads, once
    assert len(by[("ricu", "patched")]) == 24
    stock = [j for j in by[("ricu", "stock")] if j.stage != "import"]
    assert (
        len(stock) == 4 and {j.threads for j in stock} == {8} and {j.repeat for j in stock} == {0}
    )
    assert all(j.n_workers == 1 for j in jobs if j.tool == "ricu")
    assert len({j.key for j in jobs}) == len(jobs)


def test_plan_sic_ricu_is_patched_only():
    """SICdb: stock ricu cannot import it, so import and load/grid run patched, with no stock row."""
    jobs = rc.plan_jobs(CFG, WORKLOADS, ["sic"], max_repeats=1)
    ricu = [j for j in jobs if j.tool == "ricu"]
    assert {j.variant for j in ricu} == {"patched"}
    assert len([j for j in ricu if j.stage == "import"]) == 2
    assert len(ricu) == 10 and len([j for j in jobs if j.tool == "pricu"]) == 12


def test_plan_order_and_exclusions():
    jobs = rc.plan_jobs(CFG, WORKLOADS, ["eicu", "mimic"])
    assert [j.source for j in jobs] == sorted((j.source for j in jobs), key=["eicu", "mimic"].index)
    first = [j for j in jobs if j.source == "eicu"]
    assert first[0].stage == "import"
    assert not [j for j in jobs if j.source == "eicu" and j.workload == "grid" and j.n_workers == 4]
    assert [j for j in jobs if j.source == "mimic" and j.workload == "grid" and j.n_workers == 4]
    assert not [j for j in jobs if j.stage == "import" and j.n_workers != 1]
    # tools alternate within a cell
    cell = [
        j.tool for j in jobs if j.source == "mimic" and j.workload == "load_hr" and j.threads == 1
    ]
    assert cell[:2] == ["pricu", "ricu"]


def test_plan_filters():
    jobs = rc.plan_jobs(
        CFG,
        WORKLOADS,
        ["mimic"],
        tools=["ricu"],
        only_workloads=["grid"],
        only_settings=["default"],
        only_variants=["patched"],
        max_repeats=1,
    )
    assert [j.id for j in jobs] == ["mimic.ricu.grid.t8.w1.patched.r0"]


def _run(job, status):
    return {
        "source": job.source,
        "tool": job.tool,
        "workload": job.workload,
        "threads": job.threads,
        "n_workers": job.n_workers,
        "variant": job.variant,
        "repeat": job.repeat,
        "status": status,
    }


def test_finished_rules():
    jobs = rc.plan_jobs(CFG, WORKLOADS, ["mimic"], tools=["ricu"], max_repeats=1)
    a, b, c, d = jobs[:4]
    runs = [
        _run(a, "timeout"),
        _run(b, "killed"),
        _run(c, "killed"),
        _run(c, "killed"),
        _run(d, "error"),
    ]
    assert rc.finished(runs, 2) == {a.key, c.key, d.key}
    assert rc.finished(runs, 2, retry_errors=True) == {a.key, c.key}


def test_lane_lock_owner(tmp_path):
    lock = rc.LaneLock(tmp_path / "lock", "test", poll_s=0.01)
    lock.acquire("job1")
    owner = (tmp_path / "lock" / "owner").read_text().split()
    assert owner[:3] == [str(os.getpid()), "test", "job1"]
    lock.release()
    assert not (tmp_path / "lock").exists()
    # a lock held by someone else is left alone
    (tmp_path / "lock").mkdir()
    (tmp_path / "lock" / "owner").write_text("1 other\n")
    with pytest.warns(UserWarning):
        lock.release()
    assert (tmp_path / "lock").exists()


def test_mirror_raw(tmp_path):
    raw = tmp_path / "raw"
    (raw / "hosp").mkdir(parents=True)
    (raw / "hosp" / "a.csv.gz").write_text("x")
    (raw / "b.csv").write_text("x")
    (raw / "b.parquet").write_text("x")
    (raw / "parts").mkdir()
    (raw / "parts" / "1.fst").write_text("x")
    dst = tmp_path / "dst"
    assert rc.mirror_raw(raw, dst) == 2
    assert (dst / "hosp").is_dir() and not (dst / "hosp").is_symlink()
    assert (dst / "hosp" / "a.csv.gz").is_symlink()
    assert not (dst / "b.parquet").exists() and not (dst / "parts").exists()


def test_mirror_raw_follows_linked_dirs(tmp_path):
    (tmp_path / "download" / "icu").mkdir(parents=True)
    (tmp_path / "download" / "icu" / "a.csv.gz").write_text("x")
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "icu").symlink_to(tmp_path / "download" / "icu")
    dst = tmp_path / "dst"
    assert rc.mirror_raw(raw, dst) == 1
    assert (dst / "icu").is_dir() and not (dst / "icu").is_symlink()
    assert (dst / "icu" / "a.csv.gz").is_symlink()



def test_mirror_raw_link_cycle(tmp_path):
    raw = tmp_path / "raw"
    (raw / "icu").mkdir(parents=True)
    (raw / "icu" / "a.csv.gz").write_text("x")
    (raw / "icu" / "back").symlink_to(raw)
    dst = tmp_path / "dst"
    assert rc.mirror_raw(raw, dst) == 1
    assert not (dst / "icu" / "back").exists()

def test_demo_needs_smoke():
    with pytest.raises(SystemExit):
        rc.main(
            [
                "--id",
                "x",
                "--sources",
                "mimic_demo",
                "--dry-run",
                "--paths",
                str(ROOT / "config" / "bench_paths.example.json"),
            ]
        )


def test_tool_order_flips_per_repeat():
    jobs = rc.plan_jobs(
        CFG, WORKLOADS, ["mimic"], only_workloads=["load_hr"], only_settings=["single"]
    )
    order = [(j.repeat, j.tool) for j in jobs]
    assert order[:4] == [(0, "pricu"), (0, "ricu"), (1, "ricu"), (1, "pricu")]


def test_duplicate_settings_rejected():
    cfg = json.loads(json.dumps(CFG))
    cfg["settings"]["again"] = dict(cfg["settings"]["default"])
    with pytest.raises(SystemExit):
        rc.plan_jobs(cfg, WORKLOADS, ["mimic"])


def _ok_run(**detail):
    return {"status": "ok", "detail": detail}


def test_check_run():
    job = rc.Job("mimic", "ricu", "load_hr", "load", "default", 8, 1, "patched", 0)
    t8 = {"datatable": 8, "fst": 8, "readr": 8}
    run = _ok_run(threads_set=t8, threads_after=t8, patches=["fill_gaps"])
    rc.check_run(job, run)
    assert run["status"] == "ok"
    run = _ok_run(threads_set=t8, threads_after={**t8, "fst": 1}, patches=[])
    with pytest.warns(UserWarning):
        rc.check_run(job, run)
    assert run["status"] == "error" and run["detail"]["check_failed"] == ["threads", "variant"]
    imp = rc.Job("mimic", "ricu", "import", "import", "default", 8, 1, "stock", 0)
    run = _ok_run(threads_set=t8, threads_after=t8, patches=[], tables=25, expected_tables=26)
    with pytest.warns(UserWarning):
        rc.check_run(imp, run)
    assert run["detail"]["check_failed"] == ["tables"]


def test_jobs_run_in_utc(tmp_path, monkeypatch):
    # ricu's MIMIC-IV patient origin depends on the local time zone: every measured
    # process gets TZ=UTC, whatever the caller has, for both tools.
    from types import SimpleNamespace

    monkeypatch.setenv("TZ", "Europe/Zurich")
    stub = SimpleNamespace(
        paths={"sources": {"mimic": {"raw": str(tmp_path), "pricu": str(tmp_path),
                                     "ricu": str(tmp_path)}}},
        python="python", rscript="Rscript", r_scripts=tmp_path,
        workloads_file=tmp_path / "workloads.json", workloads={"load_hr": {"interval_h": 1}},
    )
    for i, tool in enumerate(("pricu", "ricu")):
        job = rc.Job("mimic", tool, "load_hr", "load", "default", 8, 1,
                     None if tool == "pricu" else "stock", 0)
        job_dir = tmp_path / f"job{i}"
        job_dir.mkdir()
        _, env, _ = rc.Campaign.command(stub, job, job_dir)
        assert env["TZ"] == rc.JOB_TZ == "UTC"
