"""SKU catalogue: 500 SKUs priced Rs 10 - Rs 5,000 in integer paise (plan section 8.3)."""

from __future__ import annotations

from generator.rng import scoped_rng

SKU_COUNT = 500


def build_prices(seed: int) -> list[int]:
    """Return unit prices in paise (multiples of 100) for SKU00001..SKU00500."""
    rng = scoped_rng(seed, "catalogue")
    prices: list[int] = []
    for _ in range(SKU_COUNT):
        u = rng.random()
        rupees = 10 + int(u * u * u * 4990)
        prices.append(rupees * 100)
    return prices


def sku_code(index: int) -> str:
    """SKU code for a zero-based catalogue index."""
    return f"SKU{index + 1:05d}"
