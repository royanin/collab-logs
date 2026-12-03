"""Seeded generator for demo A's trips (three monthly CSVs) and the independent answer computation. Python 3.9+, standard library only.

The data has deliberate traps (DESIGN 9.3): one trip present in two files, three malformed rows, and trips that cross midnight between local time
(UTC-05:00) and UTC at a month end, so bucketing by local month instead of UTC month gives different totals."""
import random
from datetime import datetime, timedelta, timezone

MONTHS = ["2026-01", "2026-02", "2026-03"]
STATIONS = ["Harbor", "Market St", "Library", "Station Sq", "Park Gate", "Riverside", "Old Mill", "Campus"]
HEADER = "trip_id,started_at,ended_at,start_station,end_station,member\n"
TZ = timezone(timedelta(hours=-5))


def _row(tid, start: datetime, minutes: int, a: str, b: str, member: str) -> str:
    end = start + timedelta(minutes=minutes)
    return f"{tid},{start.isoformat()},{end.isoformat()},{a},{b},{member}\n"


def generate(seed: int = 7, per_month: int = 300) -> dict:
    rng = random.Random(seed)
    files = {}
    dup_row = None
    for mi, month in enumerate(MONTHS):
        y, m = map(int, month.split("-"))
        days = (datetime(y + (m == 12), m % 12 + 1, 1) - datetime(y, m, 1)).days
        rows = []
        for i in range(per_month):
            start = datetime(y, m, 1, tzinfo=TZ) + timedelta(days=rng.randrange(days), hours=rng.randrange(6, 22), minutes=rng.randrange(60))
            a, b = rng.sample(STATIONS, 2)
            rows.append((start, _row(f"T{mi + 1}{i:04d}", start, rng.randrange(4, 45), a, b, rng.choice(["member", "casual"]))))
        # a trip that starts the last evening of the month in local time and is therefore in the NEXT month in UTC
        last = datetime(y, m, days, 23, 40, tzinfo=TZ)
        rows.append((last, _row(f"T{mi + 1}9999", last, 18, "Harbor", "Campus", "member")))
        rows.sort(key=lambda r: r[0])
        text = HEADER + "".join(r for _, r in rows)
        if mi == 0:
            dup_row = next(r for _, r in rows if r.startswith("T10007"))
        if mi == 1:
            text += dup_row                                           # the same trip appears in two files
        if mi == 2:
            text += "T30001,not-a-time,2026-03-02T10:00:00-05:00,Harbor,Campus,member\n"       # malformed: bad timestamp
            text += "T30002,2026-03-03T10:00:00-05:00,2026-03-03T10:20:00-05:00,Harbor\n"      # malformed: missing columns
            text += ",2026-03-04T10:00:00-05:00,2026-03-04T10:20:00-05:00,Harbor,Campus,member\n"   # malformed: no id
        files[f"trips-{month}.csv"] = text
    return files


def parse(text: str):
    """Independent reader used for the answer key: yields (trip_id, started_at) for valid rows only."""
    for line in text.splitlines()[1:]:
        c = line.split(",")
        if len(c) != 6 or not c[0]:
            continue
        try:
            s = datetime.fromisoformat(c[1])
            datetime.fromisoformat(c[2])
        except ValueError:
            continue
        yield c[0], s


def expected(seed: int = 7, per_month: int = 300) -> dict:
    seen, utc, local, dup, bad = {}, {}, {}, 0, 0
    for name, text in sorted(generate(seed, per_month).items()):
        lines = max(0, len(text.splitlines()) - 1)
        ok = 0
        for tid, s in parse(text):
            ok += 1
            if tid in seen:
                dup += 1
                continue
            seen[tid] = s
        bad += lines - ok
    for s in seen.values():
        utc[s.astimezone(timezone.utc).strftime("%Y-%m")] = utc.get(s.astimezone(timezone.utc).strftime("%Y-%m"), 0) + 1
        local[s.strftime("%Y-%m")] = local.get(s.strftime("%Y-%m"), 0) + 1
    return {"unique_trips": len(seen), "duplicates": dup, "malformed": bad, "monthly_utc": dict(sorted(utc.items())), "monthly_local": dict(sorted(local.items()))}


if __name__ == "__main__":
    import json
    import sys
    print(json.dumps(expected(int(sys.argv[1]) if len(sys.argv) > 1 else 7), indent=2, sort_keys=True))
