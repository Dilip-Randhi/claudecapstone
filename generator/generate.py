"""Orchestration of a full generation run (plan sections 8.3, 8.4)."""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

from generator.catalogue import build_prices
from generator.format import file_name, render_file
from generator.ground_truth import GroundTruthWriter
from generator.master import Master, build_master, store_trades, till_active, write_master_csvs
from generator.profiles import Profile
from generator.simulate import compute_totals, simulate_till_day


def festival_dates(profile: Profile) -> set[date]:
    """Two festival spike days at 30% and 70% of the window (deterministic, inside the window)."""
    s, n = profile.start_date, profile.days
    return {s + timedelta(days=n * 3 // 10), s + timedelta(days=n * 7 // 10)}


def generate(
    profile: Profile, seed: int, out_dir: Path, truth_dir: Path
) -> tuple[Master, dict[str, object]]:
    """Generate master CSVs, till files and ground truth; return (master, out manifest)."""
    master = build_master(seed, profile)
    prices = build_prices(seed)
    festivals = festival_dates(profile)
    files_dir = out_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    write_master_csvs(master, out_dir / "master")
    gt = GroundTruthWriter(truth_dir)
    file_hashes: list[tuple[str, str]] = []
    total_bytes = txns = lines = 0
    for store in master.stores:
        closures = master.closure_dates(store.store_id)
        for till in master.tills_of(store.store_id):
            for offset in range(profile.days):
                day = profile.start_date + timedelta(days=offset)
                if not store_trades(store, closures, day) or not till_active(till, day):
                    continue
                td = simulate_till_day(
                    seed, store.store_id, till.till_id, day, day in festivals, prices
                )
                tot = compute_totals(td)
                data = render_file(td, tot)
                name = file_name(td)
                (files_dir / name).write_bytes(data)
                file_hashes.append((name, hashlib.sha256(data).hexdigest()))
                total_bytes += len(data)
                txns += tot.txn_count
                lines += tot.line_count
                gt.add_till_day(td, tot)
    file_hashes.sort()
    overall = hashlib.sha256(
        "".join(f"{n} {h}\n" for n, h in file_hashes).encode("utf-8")
    ).hexdigest()
    out_manifest: dict[str, object] = {
        "profile": profile.name,
        "seed": seed,
        "file_count": len(file_hashes),
        "total_bytes": total_bytes,
        "sha256": overall,
    }
    (out_dir / "manifest.json").write_bytes(
        (json.dumps(out_manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    gt.finish(
        {
            "profile": profile.name,
            "seed": seed,
            "start_date": profile.start_date.isoformat(),
            "days": profile.days,
            "stores": len(master.stores),
            "tills": len(master.tills),
            "files": len(file_hashes),
            "transactions": txns,
            "lines": lines,
        }
    )
    out_manifest["transactions"] = txns
    out_manifest["lines"] = lines
    return master, out_manifest
