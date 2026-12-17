"""Record builders for the till-file format (plan section 8.1)."""

from __future__ import annotations

from generator.crc import seal
from generator.simulate import TillDay, Totals

FORMAT_VERSION = "1.0"
POS_VERSION = "POSX-4.2"
FILE_SEQ = "01"


def file_name(td: TillDay) -> str:
    """``POS_<store>_<till>_<YYYYMMDD>_<seq>.psv``."""
    return f"POS_{td.store_id}_{td.till_id}_{td.business_date.strftime('%Y%m%d')}_{FILE_SEQ}.psv"


def render_records(td: TillDay, totals: Totals) -> list[str]:
    """All records of a file in order: H, (L.. P..)*, Z; each with its trailing CRC."""
    out = [
        seal(
            [
                "H",
                FORMAT_VERSION,
                td.store_id,
                td.till_id,
                td.business_date.isoformat(),
                FILE_SEQ,
                td.generated_at,
                POS_VERSION,
            ]
        )
    ]
    for t in td.txns:
        for ln in t.lines:
            out.append(
                seal(
                    [
                        "L",
                        str(t.txn_no),
                        str(ln.line_no),
                        t.ts,
                        t.txn_type,
                        ln.sku,
                        str(ln.qty),
                        str(ln.unit_price),
                        str(ln.discount),
                        str(ln.amount),
                    ]
                )
            )
        for seq, (kind, amount) in enumerate(t.tenders, start=1):
            out.append(seal(["P", str(t.txn_no), str(seq), kind, str(amount)]))
    out.append(
        seal(
            [
                "Z",
                str(totals.record_count),
                str(totals.txn_count),
                str(totals.line_count),
                str(totals.sales),
                str(totals.returns),
                str(totals.discount),
                str(totals.net),
                str(totals.cash),
                str(totals.card),
                str(totals.upi),
            ]
        )
    )
    return out


def render_file(td: TillDay, totals: Totals) -> bytes:
    """File bytes: UTF-8, ``\\n`` terminated records."""
    return ("\n".join(render_records(td, totals)) + "\n").encode("utf-8")
