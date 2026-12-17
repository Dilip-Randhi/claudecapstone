"""Deterministic RNG helpers (plan section 8.4).

Only ``random.Random.random()`` is used; every derived quantity is computed with the
integer helpers below so results do not depend on Python-version-specific algorithms.
"""

from __future__ import annotations

import hashlib
import math
import random
from bisect import bisect_right
from collections.abc import Sequence


def scoped_rng(seed: int, scope: str) -> random.Random:
    """Return a Random seeded from sha256 of ``"<seed>|<scope>"``."""
    digest = hashlib.sha256(f"{seed}|{scope}".encode()).digest()
    return random.Random(int.from_bytes(digest, "big"))


def rand_below(rng: random.Random, n: int) -> int:
    """Return an int in [0, n)."""
    return int(rng.random() * n)


def weighted_index(rng: random.Random, cum_weights: Sequence[int]) -> int:
    """Pick an index given cumulative integer weights."""
    return bisect_right(cum_weights, rand_below(rng, cum_weights[-1]))


def permutation(rng: random.Random, n: int) -> list[int]:
    """Fisher-Yates permutation of range(n) using only rng.random()."""
    items = list(range(n))
    for i in range(n - 1, 0, -1):
        j = rand_below(rng, i + 1)
        items[i], items[j] = items[j], items[i]
    return items


_POISSON_LIMITS: dict[float, float] = {}


def poisson(rng: random.Random, lam: float) -> int:
    """Poisson variate by Knuth's method; exp(-lam) is cached per lambda."""
    limit = _POISSON_LIMITS.get(lam)
    if limit is None:
        limit = math.exp(-lam)
        _POISSON_LIMITS[lam] = limit
    k = 0
    p = 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1
