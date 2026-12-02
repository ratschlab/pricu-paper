from figures import plot_pipeline


def test_writes_pdf_reproducibly(tmp_path):
    out = []
    for name in ("a", "b"):
        d = tmp_path / name
        assert plot_pipeline.main(["--out-dir", str(d)]) == 0
        out.append((d / "pipeline.pdf").read_bytes())
    assert out[0].startswith(b"%PDF") and out[0] == out[1]


def test_names_only_public_api():
    # Function names drawn in the panel must exist in pricu's public API.
    import inspect

    import pytest

    pricu = pytest.importorskip("pricu")
    src = inspect.getsource(plot_pipeline)
    for fn in ("import_src", "attach_src", "load_concepts", "extract_ts", "export_meds"):
        assert f'"{fn}"' in src
        assert fn in pricu.__all__
