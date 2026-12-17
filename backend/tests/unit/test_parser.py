"""Parser and validation unit tests (T06): worked example, tampered variants, F01-F09, E01-E07."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from posrecon.ingest.crc import crc32_hex, crc_ok, seal
from posrecon.ingest.model import Eligibility, FileStatus, ParseResult
from posrecon.ingest.parser import parse_file
from posrecon.ingest.validate import MAX_FILE_BYTES

FIXTURE = (
    Path(__file__).parents[3] / "generator" / "tests" / "fixtures" / "POS_S012_T03_20261201_01.psv"
)
NAME = "POS_S012_T03_20261201_01.psv"
NOW = datetime(2026, 12, 2, 0, 5, tzinfo=UTC)


def ok_lookup(store: str, till: str, day: date) -> Eligibility:
    return Eligibility.OK


def parse(
    data: bytes | str, name: str = NAME, lookup=ok_lookup, now: datetime = NOW, **kw
) -> ParseResult:  # type: ignore[no-untyped-def]
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return parse_file(raw, file_name=name, now=now, lookup=lookup, **kw)


def fixture_lines() -> list[str]:
    return FIXTURE.read_text(encoding="utf-8").splitlines()


def codes(res: ParseResult) -> list[tuple[int, str]]:
    return [(r.source_line_no, r.code) for r in res.rejected_rows]


def join(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"


def test_worked_example_parses_complete() -> None:
    res = parse(FIXTURE.read_bytes())
    assert res.status is FileStatus.PARSED
    assert res.header is not None and res.header.store_id == "S012" and res.header.file_seq == 1
    assert len(res.lines) == 3 and len(res.payments) == 2
    assert res.rejected_rows == [] and res.has_valid_trailer and res.record_rows == 7
    t = res.trailer
    assert t is not None
    assert (t.record_count, t.txn_count, t.line_count) == (7, 2, 3)
    assert (t.sales_paise, t.returns_paise, t.discount_paise, t.net_sales_paise) == (
        449800, 100000, 5000, 349800,
    )  # fmt: skip
    assert (t.cash_paise, t.card_paise, t.upi_paise) == (-100000, 0, 449800)
    assert res.lines[1].line_amount_paise == 50000 and res.lines[2].line_amount_paise == -100000
    assert res.lines[0].txn_ts == "2026-12-01T04:33:11.000000Z"  # 10:03:11+05:30 in UTC
    assert all(type(v) is int for v in (t.net_sales_paise, res.lines[0].unit_price_paise))


def test_crc_helpers() -> None:
    for line in fixture_lines():
        assert crc_ok(line)
        assert seal(line.rsplit("|", 1)[0].split("|")) == line
    assert crc32_hex("") == "00000000"
    assert not crc_ok("no pipes") and not crc_ok("a|XXXXXXXX") and not crc_ok("a|E2C81C58")


def test_content_hash_ignores_file_metadata() -> None:
    lines = fixture_lines()
    a = parse(join(lines))
    hdr = seal(
        ["H", "1.0", "S012", "T03", "2026-12-01", "02", "2026-12-03T01:00:00+05:30", "POSX-9"]
    )
    b = parse(join([hdr, *lines[1:]]), name="POS_S012_T03_20261201_02.psv")
    assert [x.content_hash for x in a.lines] == [x.content_hash for x in b.lines]
    assert [x.content_hash for x in a.payments] == [x.content_hash for x in b.payments]
    assert a.trailer is not None and b.trailer is not None
    assert a.trailer.content_hash == b.trailer.content_hash
    assert a.lines[0].content_hash != a.lines[1].content_hash
    assert a.lines[0].source_line_no == 2


def test_crlf_and_blank_lines_tolerated() -> None:
    res = parse("\r\n".join(fixture_lines()) + "\r\n\r\n")
    assert res.status is FileStatus.PARSED and res.rejected_rows == []


# ------------------------------------------------------------------ file-level rejects
@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "F01"),
        (b"  \n\n", "F01"),
        (b"\xff\xfe\x00\x01", "F01"),
        (b"H|1.0\x00|S012", "F01"),
        (b"L|1|1\n", "F02"),
        (b"\xef\xbb\xbfH|1.0\n", "F02"),
    ],
)
def test_unreadable_or_wrong_first_record(data: bytes, code: str) -> None:
    res = parse(data)
    assert res.status is FileStatus.REJECTED and res.reject_code == code
    assert res.lines == [] and res.payments == [] and res.trailer is None


def hdr(**over: str) -> str:
    f = {
        "ver": "1.0", "store": "S012", "till": "T03", "date": "2026-12-01", "seq": "01",
        "gen": "2026-12-02T00:12:09+05:30", "pos": "POSX-4.2",
    }  # fmt: skip
    f.update(over)
    return seal(["H", f["ver"], f["store"], f["till"], f["date"], f["seq"], f["gen"], f["pos"]])


def with_header(h: str) -> str:
    return join([h, *fixture_lines()[1:]])


def test_f03_header_crc_and_fields() -> None:
    lines = fixture_lines()
    bad_crc = lines[0][:-1] + ("0" if lines[0][-1] != "0" else "1")
    assert parse(join([bad_crc, *lines[1:]])).reject_code == "F03"
    assert parse(with_header(seal(["H", "1.0", "S012"]))).reject_code == "F03"
    assert parse(with_header(hdr(date="2026-13-45"))).reject_code == "F03"
    assert parse(with_header(hdr(gen="2026-12-02T00:12:09"))).reject_code == "F03"  # no offset
    assert parse(with_header(hdr(store="X1"))).reject_code == "F03"


def test_f07_version() -> None:
    res = parse(with_header(hdr(ver="2.0")))
    assert res.reject_code == "F07" and res.status is FileStatus.REJECTED


def test_f04_f05_use_lookup() -> None:
    def unknown(s: str, t: str, d: date) -> Eligibility:
        return Eligibility.UNKNOWN

    def inactive(s: str, t: str, d: date) -> Eligibility:
        return Eligibility.INACTIVE

    assert parse(FIXTURE.read_bytes(), lookup=unknown).reject_code == "F04"
    assert parse(FIXTURE.read_bytes(), lookup=inactive).reject_code == "F05"


@pytest.mark.parametrize(
    "name",
    [
        "POS_S012_T04_20261201_01.psv",
        "POS_S012_T03_20261202_01.psv",
        "POS_S012_T03_20261201_02.psv",
        "anything.psv",
        "../POS_S012_T03_20261201_01.psv",
    ],
)
def test_f06_name_mismatch(name: str) -> None:
    assert parse(FIXTURE.read_bytes(), name=name).reject_code == "F06"


def test_f08_oversize_does_not_need_content() -> None:
    res = parse(b"", size_bytes=MAX_FILE_BYTES + 1)
    assert res.reject_code == "F08"
    assert parse(FIXTURE.read_bytes(), size_bytes=MAX_FILE_BYTES).status is FileStatus.PARSED


def test_f09_future_and_too_old() -> None:
    future = datetime(2026, 11, 30, 12, tzinfo=UTC)
    assert parse(FIXTURE.read_bytes(), now=future).reject_code == "F09"
    # IST date boundary: 2026-12-01 20:00 UTC is already 2026-12-02 IST; business date 12-01 is fine
    assert parse(FIXTURE.read_bytes(), now=datetime(2026, 12, 1, 0, 0, tzinfo=UTC)).status is (
        FileStatus.PARSED
    )
    old_ok = datetime(2028, 1, 5, tzinfo=UTC)  # 400 days after 2026-12-01 is 2028-01-05
    assert parse(FIXTURE.read_bytes(), now=old_ok).status is FileStatus.PARSED
    assert parse(FIXTURE.read_bytes(), now=datetime(2028, 1, 6, tzinfo=UTC)).reject_code == "F09"


# ------------------------------------------------------------------ row errors
def replace_line(i: int, new: str) -> str:
    lines = fixture_lines()
    lines[i] = new
    return join(lines)


def test_e01_crc_mismatch_row_rejected_rest_loaded() -> None:
    lines = fixture_lines()
    tampered = lines[1].replace("399800", "399801")
    res = parse(replace_line(1, tampered))
    assert codes(res) == [(2, "E01")]
    assert len(res.lines) == 2 and res.status is FileStatus.PARSED  # Z still matches record count
    assert res.rejected_rows[0].excerpt == tampered[:200]


def test_e02_field_count_and_unknown_type() -> None:
    assert codes(parse(replace_line(1, seal(["L", "1", "1", "x"])))) == [(2, "E02")]
    assert codes(parse(replace_line(1, seal(["Q", "1"])))) == [(2, "E02")]
    assert codes(parse(replace_line(3, seal(["P", "1", "1", "UPI", "449800", "9"])))) == [
        (4, "E02")
    ]


def test_e03_bad_values() -> None:
    base = ["L", "1", "1", "2026-12-01T10:03:11+05:30", "SALE", "SKU1", "2", "100", "0", "200"]

    def mutate(idx: int, value: str) -> str:
        f = list(base)
        f[idx] = value
        return seal(f)

    for idx, value in [
        (1, "0"), (1, "abc"), (2, "0"), (2, "40000"), (3, "garbage"), (3, "2026-12-01T10:03:11"),
        (4, "REFUND"), (5, "bad sku"), (6, "0"), (6, "1.5"), (7, "-1"), (8, "-5"), (9, "2e2"),
    ]:  # fmt: skip
        res = parse(replace_line(1, mutate(idx, value)))
        assert codes(res) == [(2, "E03")], (idx, value)
    assert codes(parse(replace_line(3, seal(["P", "1", "1", "BITCOIN", "1"])))) == [(4, "E03")]
    assert codes(parse(replace_line(3, seal(["P", "1", "0", "UPI", "1"])))) == [(4, "E03")]
    assert codes(parse(replace_line(3, seal(["P", "1", "1", "UPI", "1.5"])))) == [(4, "E03")]
    z = ["Z", "7", "2", "3", "449800", "100000", "5000", "349800", "-100000", "0", "x"]
    res = parse(replace_line(6, seal(z)))
    assert codes(res) == [(7, "E03")] and res.status is FileStatus.PARSED_INCOMPLETE
    assert res.trailer is None and not res.has_valid_trailer
    z[10] = "1"
    z[2] = "-2"
    assert codes(parse(replace_line(6, seal(z)))) == [(7, "E03")]


def test_e04_line_arithmetic() -> None:
    row = seal(
        ["L", "1", "1", "2026-12-01T10:03:11+05:30", "SALE", "SKU1", "2", "199900", "0", "1"]
    )
    assert codes(parse(replace_line(1, row))) == [(2, "E04")]
    ret = seal(
        ["L", "2", "1", "2026-12-01T18:47:02+05:30", "RETURN", "SKU1", "1", "100000", "0", "100000"]
    )
    assert codes(parse(replace_line(4, ret))) == [(5, "E04")]  # return must be negative


@pytest.mark.parametrize(
    ("ts", "ok"),
    [
        ("2026-11-30T23:59:59+05:30", False),
        ("2026-12-01T00:00:00+05:30", True),
        ("2026-12-02T05:59:59+05:30", True),
        ("2026-12-02T06:00:00+05:30", False),
        ("2026-12-01T20:00:00+00:00", True),  # 01:30 IST on D+1
        ("2026-12-01T23:30:00+00:00", True),  # 05:00 IST on D+1
        ("2026-12-02T00:30:00+00:00", False),  # 06:00 IST on D+1
    ],
)
def test_e05_timestamp_window(ts: str, ok: bool) -> None:
    row = seal(["L", "1", "1", ts, "SALE", "SKU1", "2", "199900", "0", "399800"])
    res = parse(replace_line(1, row))
    assert (codes(res) == []) is ok
    if not ok:
        assert codes(res) == [(2, "E05")]


def test_e06_record_after_trailer_and_e07_second_header_trailer() -> None:
    lines = fixture_lines()
    after = parse(join([*lines, lines[1]]))
    assert codes(after) == [(8, "E06")] and after.status is FileStatus.PARSED_INCOMPLETE
    second_z = parse(join([*lines, lines[-1]]))
    assert codes(second_z) == [(8, "E07")]
    second_h = parse(join([*lines[:3], lines[0], *lines[3:]]))
    assert codes(second_h) == [(4, "E07")]
    assert second_h.trailer is not None and second_h.status is FileStatus.PARSED_INCOMPLETE


# ------------------------------------------------------------------ completeness
def test_truncated_without_trailer_is_incomplete() -> None:
    lines = fixture_lines()
    res = parse(join(lines[:4]))
    assert res.status is FileStatus.PARSED_INCOMPLETE and res.trailer is None
    assert len(res.lines) == 2 and len(res.payments) == 1 and not res.has_valid_trailer


def test_cut_off_last_row_is_e01_and_incomplete() -> None:
    text = FIXTURE.read_text(encoding="utf-8")
    res = parse(text[: len(text) - 12])  # chops into the Z record
    assert res.status is FileStatus.PARSED_INCOMPLETE
    assert codes(res) == [(7, "E01")] and res.trailer is None


def test_record_count_mismatch_is_incomplete_but_trailer_kept() -> None:
    lines = fixture_lines()
    z = lines[-1].split("|")
    z[1] = "9"
    res = parse(join([*lines[:-1], seal(z[:-1])]))
    assert res.status is FileStatus.PARSED_INCOMPLETE
    assert res.trailer is not None and res.trailer.record_count == 9 and res.has_valid_trailer


def test_inconsistent_trailer_still_stored() -> None:
    lines = fixture_lines()
    z = lines[-1].split("|")
    z[7] = "1"  # net != sales - returns (rule R02 will fail later)
    res = parse(join([*lines[:-1], seal(z[:-1])]))
    assert res.status is FileStatus.PARSED and res.trailer is not None
    assert res.trailer.net_sales_paise == 1


def test_missing_trailing_newline_ok() -> None:
    assert parse("\n".join(fixture_lines())).status is FileStatus.PARSED


def test_long_excerpt_truncated_to_200() -> None:
    long_row = "L|" + "x" * 500
    res = parse(replace_line(1, long_row))
    assert len(res.rejected_rows[0].excerpt) == 200
