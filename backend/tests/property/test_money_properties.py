from hypothesis import given
from hypothesis import strategies as st

from posrecon.money import format_rupees, parse_rupees_to_paise


@given(st.integers(min_value=-(10**14), max_value=10**14))
def test_format_then_parse_roundtrips(paise: int) -> None:
    text = format_rupees(paise).replace("₹", "").replace(",", "")
    assert parse_rupees_to_paise(text) == paise
