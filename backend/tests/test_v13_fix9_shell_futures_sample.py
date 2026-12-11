"""V13 final walk: "Load 50 files" was answered by "47 datasets written (47 new)" with no word on the other three. The answer now says
how many files were read, which datasets were written from more than one file (with the bar size), and how many files were not read.
The keys below are synthetic (named like the owner's sample: YMZ26_1m and YM_cnbc_front_1m both go into YMZ2026 at 1m)."""
from strata.data.store import DatasetKey
from strata.futures import web


def k(sym: str, res: str) -> DatasetKey:
    return DatasetKey("cnbc", sym, "futures", "trade", res)


def test_files_that_share_a_dataset_are_named_with_the_count_of_files():
    keys = [k("ESZ2026", "1m"), k("YMZ2026", "1m"), k("YMZ2026", "1m"), k("YMZ2026", "5m"), k("YMZ2026", "5m"), k("YMZ2026", "60m"), k("YMZ2026", "60m")]
    w = web._files_words(7, keys)
    assert w["files"] == 7 and w["files_loaded"] == 7 and w["files_skipped"] == 0
    assert [(r["symbol"], r["res"], r["files"]) for r in w["repeated"]] == [("YMZ2026", "1m", 2), ("YMZ2026", "5m", 2), ("YMZ2026", "60m", 2)]
    assert w["files_note"].startswith("7 files were read into 4 datasets: 3 of the files hold bars of a dataset another file also holds")
    assert "YMZ2026 at 1m, YMZ2026 at 5m, YMZ2026 at 60m" in w["files_note"]


def test_a_file_that_was_not_read_is_counted_and_one_file_per_dataset_needs_no_note():
    w = web._files_words(3, [k("ESZ2026", "1m"), k("NQZ2026", "1m")])
    assert w["repeated"] == [] and w["files_skipped"] == 1
    assert w["files_note"] == "1 file of the folder was not recognised as part of the sample and not loaded."
    assert web._files_words(2, [k("ESZ2026", "1m"), k("NQZ2026", "1m")])["files_note"] is None


def test_loading_the_sample_says_how_the_files_became_datasets(tmp_path, monkeypatch):
    folder = tmp_path / "imports" / "futures_sample"
    folder.mkdir(parents=True)
    for name in ("YMZ26_1m_cnbc", "YM_cnbc_front_1m_cnbc", "ESZ26_1d_cnbc"):
        (folder / f"{name}.parquet").write_bytes(b"")
    from strata.futures import providers
    monkeypatch.setattr(web, "_data_dir", lambda: tmp_path)
    monkeypatch.setattr(web, "_fs", lambda: type("FS", (), {"keys": lambda self: []})())
    monkeypatch.setattr(providers, "ingest_scout_files", lambda fs, f: [k("YMZ2026", "1m"), k("YMZ2026", "1m"), k("ESZ2026", "1d")])
    r = web.load_sample(True)
    assert r["datasets_written"] == 2 and r["files"] == 3 and r["files_loaded"] == 3
    assert "3 files were read into 2 datasets: 1 of the files holds" in r["files_note"] and "YMZ2026 at 1m" in r["files_note"]
