"""Store / till master data and calendar events (plan sections 8.3, 8.4).

Calendar semantics used throughout:
* a store trades on ``d`` iff ``opened_on <= d`` and (``closed_on`` is empty or ``d < closed_on``)
  and ``d`` is not a store-closure day;
* a till is active on ``d`` iff ``active_from <= d`` and (``active_to`` is empty or ``d <= active_to``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from generator.profiles import Profile
from generator.rng import permutation, rand_below, scoped_rng

# (city, latitude, longitude, region)
CITIES: tuple[tuple[str, str, str, str], ...] = (
    ("Mumbai", "19.0760", "72.8777", "West"),
    ("Delhi", "28.6139", "77.2090", "North"),
    ("Bengaluru", "12.9716", "77.5946", "South"),
    ("Pune", "18.5204", "73.8567", "West"),
    ("Chennai", "13.0827", "80.2707", "South"),
    ("Hyderabad", "17.3850", "78.4867", "South"),
    ("Kolkata", "22.5726", "88.3639", "East"),
    ("Ahmedabad", "23.0225", "72.5714", "West"),
    ("Jaipur", "26.9124", "75.7873", "North"),
    ("Kochi", "9.9312", "76.2673", "South"),
    ("Lucknow", "26.8467", "80.9462", "North"),
    ("Chandigarh", "30.7333", "76.7794", "North"),
    ("Indore", "22.7196", "75.8577", "Central"),
    ("Bhopal", "23.2599", "77.4126", "Central"),
    ("Nagpur", "21.1458", "79.0882", "Central"),
    ("Surat", "21.1702", "72.8311", "West"),
    ("Vadodara", "22.3072", "73.1812", "West"),
    ("Coimbatore", "11.0168", "76.9558", "South"),
    ("Visakhapatnam", "17.6868", "83.2185", "South"),
    ("Patna", "25.5941", "85.1376", "East"),
    ("Bhubaneswar", "20.2961", "85.8245", "East"),
    ("Guwahati", "26.1445", "91.7362", "East"),
    ("Ranchi", "23.3441", "85.3096", "East"),
    ("Raipur", "21.2514", "81.6296", "Central"),
    ("Dehradun", "30.3165", "78.0322", "North"),
    ("Amritsar", "31.6340", "74.8723", "North"),
    ("Ludhiana", "30.9010", "75.8573", "North"),
    ("Kanpur", "26.4499", "80.3319", "North"),
    ("Varanasi", "25.3176", "82.9739", "North"),
    ("Agra", "27.1767", "78.0081", "North"),
    ("Nashik", "19.9975", "73.7898", "West"),
    ("Thane", "19.2183", "72.9781", "West"),
    ("Mysuru", "12.2958", "76.6394", "South"),
    ("Mangaluru", "12.9141", "74.8560", "South"),
    ("Thiruvananthapuram", "8.5241", "76.9366", "South"),
    ("Madurai", "9.9252", "78.1198", "South"),
    ("Vijayawada", "16.5062", "80.6480", "South"),
    ("Jodhpur", "26.2389", "73.0243", "North"),
    ("Udaipur", "24.5854", "73.7125", "North"),
    ("Panaji", "15.4909", "73.8278", "West"),
)

# 10 stores x 3 + 22 x 4 + 6 x 5 + 2 x 6 = 160 tills.
TILL_COUNT_POOL: tuple[int, ...] = (3,) * 10 + (4,) * 22 + (5,) * 6 + (6,) * 2


@dataclass(frozen=True)
class Store:
    """One row of ref_store."""

    store_id: str
    store_name: str
    city: str
    region: str
    latitude: str
    longitude: str
    timezone: str
    opened_on: date
    closed_on: date | None


@dataclass(frozen=True)
class Till:
    """One row of ref_till."""

    store_id: str
    till_id: str
    active_from: date
    active_to: date | None


@dataclass(frozen=True)
class StoreClosure:
    """One row of ref_store_closure."""

    store_id: str
    business_date: date
    reason: str


@dataclass
class Master:
    """All master data of a generated data set."""

    stores: list[Store]
    tills: list[Till]
    store_closures: list[StoreClosure] = field(default_factory=list)
    till_closures: list[tuple[str, str, date, str]] = field(default_factory=list)

    def tills_of(self, store_id: str) -> list[Till]:
        """Tills of one store sorted by till id."""
        return sorted((t for t in self.tills if t.store_id == store_id), key=lambda t: t.till_id)

    def closure_dates(self, store_id: str) -> set[date]:
        """Planned closure days of one store."""
        return {c.business_date for c in self.store_closures if c.store_id == store_id}


def store_trades(store: Store, closures: set[date], day: date) -> bool:
    """True if the store is open for business on ``day``."""
    if day < store.opened_on or (store.closed_on is not None and day >= store.closed_on):
        return False
    return day not in closures


def till_active(till: Till, day: date) -> bool:
    """True if the till is in service on ``day``."""
    return day >= till.active_from and (till.active_to is None or day <= till.active_to)


def build_master(seed: int, profile: Profile) -> Master:
    """Build stores, tills and calendar events for a profile (fast; no transactions).

    Stores are selected first (seed-determined permutation), then the mid-period events
    (close, open, till add, till retire, two planned closure days) are placed on the
    selected stores in permutation order so they always occur inside the window.
    """
    n_all = len(CITIES)
    start, days = profile.start_date, profile.days
    counts_rng = scoped_rng(seed, "master.tillcounts")
    counts = [TILL_COUNT_POOL[i] for i in permutation(counts_rng, n_all)]
    open_rng = scoped_rng(seed, "master.opened")
    opened = [date(2019, 1, 1) + timedelta(days=rand_below(open_rng, 2000)) for _ in range(n_all)]
    order = permutation(scoped_rng(seed, "master.select"), n_all)[: profile.stores]

    def ev(rank: int) -> int | None:
        return order[rank] if rank < len(order) else None

    close_idx, open_idx = ev(0), ev(1)
    add_idx, retire_idx = ev(2), ev(3)
    closure_a, closure_b = ev(4), ev(5)
    mid = start + timedelta(days=days // 2)

    stores: list[Store] = []
    tills: list[Till] = []
    for idx in sorted(order):
        city, lat, lon, region = CITIES[idx]
        store_id = f"S{idx + 1:03d}"
        opened_on = opened[idx]
        closed_on: date | None = None
        if idx == close_idx:
            closed_on = start + timedelta(days=days * 2 // 3)
        if idx == open_idx:
            opened_on = start + timedelta(days=days // 3)
        stores.append(
            Store(
                store_id,
                f"{city} Store",
                city,
                region,
                lat,
                lon,
                "Asia/Kolkata",
                opened_on,
                closed_on,
            )
        )
        for t in range(1, counts[idx] + 1):
            active_from, active_to = opened_on, None
            if idx == add_idx and t == counts[idx]:
                active_from = mid
            if closed_on is not None:  # ref_till alone must describe the closure
                active_to = closed_on - timedelta(days=1)
            if idx == retire_idx and t == 1:
                active_to = mid - timedelta(days=1)
            tills.append(Till(store_id, f"T{t:02d}", active_from, active_to))

    closures: list[StoreClosure] = []
    if closure_a is not None:
        closures.append(
            StoreClosure(
                f"S{closure_a + 1:03d}",
                start + timedelta(days=days * 2 // 5),
                "PLANNED_MAINTENANCE",
            )
        )
    if closure_b is not None:
        closures.append(
            StoreClosure(
                f"S{closure_b + 1:03d}", start + timedelta(days=days * 3 // 5), "LOCAL_HOLIDAY"
            )
        )
    return Master(stores, tills, sorted(closures, key=lambda c: (c.store_id, c.business_date)))


def _iso(d: date | None) -> str:
    return "" if d is None else d.isoformat()


def write_master_csvs(master: Master, directory: Path) -> None:
    """Write store.csv, till.csv, store_closure.csv, till_closure.csv (columns as ref_* tables)."""
    directory.mkdir(parents=True, exist_ok=True)

    def write(name: str, header: str, rows: list[list[str]]) -> None:
        text = "".join(",".join(r) + "\n" for r in rows)
        (directory / name).write_bytes((header + "\n" + text).encode("utf-8"))

    write(
        "store.csv",
        "store_id,store_name,city,region,latitude,longitude,timezone,opened_on,closed_on",
        [
            [
                s.store_id,
                s.store_name,
                s.city,
                s.region,
                s.latitude,
                s.longitude,
                s.timezone,
                _iso(s.opened_on),
                _iso(s.closed_on),
            ]
            for s in master.stores
        ],
    )
    write(
        "till.csv",
        "store_id,till_id,active_from,active_to",
        [
            [t.store_id, t.till_id, _iso(t.active_from), _iso(t.active_to)]
            for t in sorted(master.tills, key=lambda t: (t.store_id, t.till_id))
        ],
    )
    write(
        "store_closure.csv",
        "store_id,business_date,reason",
        [[c.store_id, _iso(c.business_date), c.reason] for c in master.store_closures],
    )
    write(
        "till_closure.csv",
        "store_id,till_id,business_date,reason",
        [[a, b, _iso(c), d] for a, b, c, d in master.till_closures],
    )
