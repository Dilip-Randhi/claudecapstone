"""Naive baseline loader (T23, plan 15.3): the status quo the pipeline is compared with.

It appends every delivered file's line records, sums per store-day and "publishes" the sum. No deduplication, no
trailer check, no conflict detection, no quarantine, no rejection of bad headers. It reads the SAME delivery sequence
as the real pipeline, so the comparison is on identical input.
"""

from __future__ import annotations

from collections.abc import Iterable


def naive_publish(
    deliveries: Iterable[tuple[str, bytes]],
) -> dict[tuple[str, str], tuple[int, int]]:
    """(store_id, business_date) -> (net_paise, txn_count) after loading every file blindly."""
    out: dict[tuple[str, str], tuple[int, int]] = {}
    for _name, data in deliveries:
        records = data.decode("utf-8", errors="replace").splitlines()
        if not records or not records[0].startswith("H|"):
            continue  # not even a header: the naive loader has nothing to key it on
        head = records[0].split("|")
        if len(head) < 5:
            continue
        key = (head[2], head[4])
        net, txns = out.get(key, (0, 0))
        seen: set[str] = set()
        for rec in records[1:]:
            f = rec.split("|")
            if f[0] == "L" and len(f) > 9:
                try:
                    net += int(
                        f[9]
                    )  # line_amount_paise, signed for returns by the generator format
                except ValueError:
                    continue
                seen.add(f[1])
        out[key] = (net, txns + len(seen))
    return out
