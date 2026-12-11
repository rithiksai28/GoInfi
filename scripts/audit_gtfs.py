"""Inspect the supplied feed without changing source records."""

from pathlib import Path
import pandas as pd


def audit():
    tables = {}
    for path in sorted(Path("datasets").glob("*.txt")):
        name = path.stem.split(" (")[0]
        frame = pd.read_csv(path, dtype=str)
        tables[name] = frame
        print(
            name,
            len(frame),
            "rows;",
            frame.duplicated().sum(),
            "duplicate rows; missing:",
            frame.isna().sum()[lambda n: n > 0].to_dict(),
        )
    for child, parent, key in [
        ("routes", "agency", "agency_id"),
        ("trips", "routes", "route_id"),
        ("trips", "calendar", "service_id"),
        ("stop_times", "trips", "trip_id"),
        ("stop_times", "stops", "stop_id"),
    ]:
        print(child, key, "missing parent:", (~tables[child][key].isin(tables[parent][key])).sum())


if __name__ == "__main__":
    audit()
