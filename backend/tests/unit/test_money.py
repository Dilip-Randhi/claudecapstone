import pytest

from posrecon.money import format_rupees, parse_rupees_to_paise, require_paise


def test_format_rupees_indian_grouping() -> None:
    assert format_rupees(45230000) == "₹4,52,300.00"
    assert format_rupees(349800) == "₹3,498.00"
    assert format_rupees(5) == "₹0.05"
    assert format_rupees(0) == "₹0.00"
    assert format_rupees(-10000000) == "-₹1,00,000.00"


def test_parse_rupees_is_exact() -> None:
    assert parse_rupees_to_paise("4523.50") == 452350
    assert parse_rupees_to_paise("0.05") == 5
    assert parse_rupees_to_paise("-12") == -1200
    assert parse_rupees_to_paise("1999.9") == 199990


@pytest.mark.parametrize("bad", ["", "abc", "1.234", "1,000", "1e3", "."])
def test_parse_rupees_rejects_garbage(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_rupees_to_paise(bad)


def test_require_paise_rejects_float_and_bool() -> None:
    assert require_paise(10) == 10
    for bad in (1.0, True):
        with pytest.raises(TypeError):
            require_paise(bad)  # type: ignore[arg-type]
