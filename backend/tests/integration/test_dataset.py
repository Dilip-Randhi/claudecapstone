"""Dataset manager (ADR-017): reuse, no silent overwrite, regenerate, working copy, selection. Uses a stub builder."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from eval import dataset

TABLES = {
    "ref_store": "store_id TEXT",
    "ref_till": "till_id TEXT",
    "landing_source_file": "file_id INTEGER",
    "landing_file_receipt": "receipt_id INTEGER",
    "core_txn_line": "line_id INTEGER",
    "core_key_conflict": "conflict_id INTEGER",
    "recon_store_day_state": "status TEXT, business_date TEXT",
}


@pytest.fixture
def stub(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[int]:
    monkeypatch.setattr(dataset, "DATASET_DIR", tmp_path / "datasets")
    calls: list[int] = []

    def fake_build(
        days: int,
        faults: int,
        cache: Path,
        profile: str = "standard",
        seed: int = 42,
        archive_to: Path | None = None,
    ) -> None:
        calls.append(days)
        conn = sqlite3.connect(cache)
        for name, cols in TABLES.items():
            conn.execute(f"CREATE TABLE {name} ({cols})")
        conn.execute("INSERT INTO recon_store_day_state VALUES ('FINAL', '2026-12-05')")
        conn.commit()
        conn.close()
        if archive_to is not None:
            archive_to.mkdir(parents=True, exist_ok=True)
            (archive_to / "abc.psv").write_text("H|x", encoding="utf-8")

    monkeypatch.setattr(dataset, "build_seed", fake_build)
    return calls


def test_generate_is_idempotent_and_keeps_parameters_apart(stub: list[int]) -> None:
    first = dataset.ensure_dataset(5, 3)
    again = dataset.ensure_dataset(5, 3)
    other = dataset.ensure_dataset(7, 3)
    assert first == again and first != other
    assert stub == [5, 7]  # the second call reused the dataset
    manifest = (first / "manifest.json").read_text(encoding="utf-8")
    assert '"days": 5' in manifest and '"FINAL": 1' in manifest
    assert (first / "files" / "abc.psv").exists()


def test_rebuild_replaces_dataset_and_working_copy(stub: list[int]) -> None:
    folder = dataset.ensure_dataset(5, 3)
    work = dataset.working_db(folder)
    work.write_bytes(work.read_bytes() + b"\0" * 8)  # simulate UI changes
    assert (
        dataset.working_db(folder) == work
        and work.stat().st_size > (folder / "dataset.db").stat().st_size
    )
    dataset.ensure_dataset(5, 3, rebuild=True)
    assert stub == [5, 5] and not work.exists()
    assert (
        dataset.working_db(folder, reset=True).stat().st_size
        == (folder / "dataset.db").stat().st_size
    )


def test_list_and_use(stub: list[int]) -> None:
    folder = dataset.ensure_dataset(5, 3)
    with pytest.raises(SystemExit):
        dataset.set_active("missing")
    dataset.set_active(folder.name)
    listed = dataset.list_datasets()
    assert [d["key"] for d in listed] == [folder.name] and listed[0]["active"] is True
    assert dataset.main(["list"]) == 0
