"""Build data and daily puzzles for Lineup.

Reads the world-countries dataset (ODbL) and writes:
  site/lineup/data/countries.json  minimal fields per country
  site/lineup/data/puzzles.json    one puzzle per day from LAUNCH
  site/lineup/flags/*.svg          flags for the countries in the pool

Run again with a larger --days to extend the schedule. Existing days keep
their puzzle because generation is seeded per day.
"""
import argparse
import datetime as dt
import json
import random
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "package" / "countries.json"
FLAGS = ROOT / "fi" / "package" / "flags" / "4x3"
OUT = ROOT / "site" / "lineup"
LAUNCH = dt.date(2026, 12, 12)

# Countries most players will recognise. Picks lean on this list.
KNOWN = set("""
ARG AUS AUT BEL BRA CAN CHE CHL CHN COL CUB CZE DEU DNK DZA EGY ESP EST ETH FIN
FRA GBR GHA GRC HRV HUN IDN IND IRL IRN IRQ ISL ISR ITA JAM JPN KEN KOR LTU LVA
MAR MEX MNG NGA NLD NOR NZL PAK PER PHL POL PRT ROU RUS SAU SEN SRB SWE THA TUR
UKR URY USA VEN VNM ZAF BOL ECU PRY CRI PAN GTM HND NIC SLV DOM HTI MYS SGP KHM
LAO MMR NPL BGD LKA AFG KAZ UZB GEO ARM AZE BLR MDA SVK SVN BIH MNE ALB MKD BGR
LUX MLT CYP QAT ARE KWT OMN YEM JOR LBN SYR TUN LBY SDN SSD SOM TZA UGA RWA COD
COG CMR CIV MLI NER TCD AGO ZMB ZWE MOZ MDG NAM BWA PRK TWN MCO VAT AND LIE SMR
PNG FJI
""".split())

REGIONS = {
    "World": None,
    "Europe": {"Europe"},
    "Asia": {"Asia"},
    "Africa": {"Africa"},
    "the Americas": {"Americas"},
}

CATEGORIES = [
    # key, weight, question, order label (first, last)
    ("area", 5, "Sort by area", ("Largest", "Smallest")),
    ("north", 2, "Sort from north to south", ("Northernmost", "Southernmost")),
    ("west", 2, "Sort from west to east", ("Westernmost", "Easternmost")),
    ("borders", 1, "Sort by number of land neighbours", ("Most", "Fewest")),
]


def load_countries():
    data = json.loads(SRC.read_text())
    out = []
    for c in data:
        if not (c.get("unMember") or c["cca3"] in {"TWN", "VAT", "XKX", "PSE"}):
            continue
        flag = FLAGS / f"{c['cca2'].lower()}.svg"
        if not flag.exists():
            continue
        out.append({
            "id": c["cca3"],
            "cca2": c["cca2"].lower(),
            "name": c["name"]["common"],
            "region": c["region"],
            "area": c["area"],
            "lat": c["latlng"][0],
            "lng": c["latlng"][1],
            "borders": len(c.get("borders", [])),
            "known": c["cca3"] in KNOWN,
        })
    return out


def value(c, key):
    return {"area": c["area"], "north": c["lat"], "west": -c["lng"],
            "borders": c["borders"]}[key]


def far_enough(a, b, key):
    """Neighbouring answers must be clearly apart, so the puzzle is fair."""
    va, vb = value(a, key), value(b, key)
    if key == "area":
        hi, lo = max(va, vb), min(va, vb)
        return lo > 0 and hi / lo >= 1.25
    if key in ("north", "west"):
        return abs(va - vb) >= 3.0
    return abs(va - vb) >= 1


def make_puzzle(day_index, countries, recent):
    rng = random.Random(f"lineup-{day_index}")
    keys = [c[0] for c in CATEGORIES]
    weights = [c[1] for c in CATEGORIES]
    for _ in range(5000):
        key = "area" if day_index == 0 else rng.choices(keys, weights)[0]
        region = rng.choices(list(REGIONS), [4, 3, 2, 1, 2])[0]
        pool = [c for c in countries
                if (REGIONS[region] is None or c["region"] in REGIONS[region])
                and c["id"] not in recent
                # A centre point says little about where a huge country lies.
                and not (key in ("north", "west") and c["area"] > 1_500_000)]
        if key == "west" and region == "World":
            # Longitudes wrap around the date line; keep it to one region.
            continue
        known = [c for c in pool if c["known"]]
        picks = []
        for _ in range(5):
            src = known if (rng.random() < 0.85 and known) else pool
            options = [c for c in src if c not in picks]
            if not options:
                break
            picks.append(rng.choice(options))
        if len(picks) < 5:
            continue
        ordered = sorted(picks, key=lambda c: value(c, key), reverse=True)
        if not all(far_enough(a, b, key) for a, b in zip(ordered, ordered[1:])):
            continue
        start = ordered[:]
        for _ in range(50):
            rng.shuffle(start)
            if sum(a is b for a, b in zip(start, ordered)) <= 1:
                break
        return {
            "n": day_index + 1,
            "date": (LAUNCH + dt.timedelta(days=day_index)).isoformat(),
            "category": key,
            "region": region,
            "answer": [c["id"] for c in ordered],
            "start": [c["id"] for c in start],
        }
    raise RuntimeError(f"no puzzle found for day {day_index}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=730)
    args = ap.parse_args()

    countries = load_countries()
    puzzles, recent = [], []
    for i in range(args.days):
        p = make_puzzle(i, countries, set(recent))
        puzzles.append(p)
        recent = (recent + p["answer"])[-15:]

    used = {cid for p in puzzles for cid in p["answer"]}
    (OUT / "data").mkdir(parents=True, exist_ok=True)
    (OUT / "flags").mkdir(parents=True, exist_ok=True)
    slim = {c["id"]: {k: c[k] for k in ("cca2", "name", "area", "lat", "lng", "borders")}
            for c in countries if c["id"] in used}
    (OUT / "data" / "countries.json").write_text(json.dumps(slim, separators=(",", ":")))
    meta = {
        "launch": LAUNCH.isoformat(),
        "categories": {k: {"question": q, "ends": e} for k, _, q, e in CATEGORIES},
        "puzzles": puzzles,
    }
    (OUT / "data" / "puzzles.json").write_text(json.dumps(meta, separators=(",", ":")))
    for c in slim.values():
        shutil.copy(FLAGS / f"{c['cca2']}.svg", OUT / "flags" / f"{c['cca2']}.svg")

    from collections import Counter
    print(len(puzzles), "puzzles,", len(slim), "countries")
    print(Counter(p["category"] for p in puzzles))
    print(Counter(p["region"] for p in puzzles))


if __name__ == "__main__":
    main()
