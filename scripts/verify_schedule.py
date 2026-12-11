"""Optional source check for the supplied 612 x 792 point PDF. Requires PyMuPDF."""

import json
import re
from pathlib import Path
import pymupdf


def verify():
    schedule = json.loads(Path("data/college_routes.json").read_text())
    with pymupdf.open(next(Path("datasets").glob("*.pdf"))) as source:
        words = source[0].get_text("words")
    # Printed table boundaries, in PDF points. Select each name by the
    # baseline of its time cell, independently of PDF text-stream order.
    columns = [(33, 105, 140), (163, 228, 254), (279, 355, 393), (418, 500, 527)]
    bands = [(100, 222), (258, 383), (435, 617), (655, 729)]
    total = 0
    for index, route in enumerate(schedule):
        left, divider, right = columns[index % 4]
        top, bottom = bands[index // 4]
        times = sorted(
            (
                w
                for w in words
                if divider <= w[0] < right
                and top <= w[1] < bottom
                and re.fullmatch(r"\d\.\d{2}", w[4])
            ),
            key=lambda w: w[1],
        )
        records = []
        for time in times:
            names = sorted(
                (w for w in words if left <= w[0] < divider and abs(w[1] - time[1]) < 1),
                key=lambda w: w[0],
            )
            name = " ".join(w[4] for w in names)
            value = time[4].replace(".", ":").zfill(5)
            if name == "College":
                assert route["arrival"] == value
            else:
                records.append(dict(name=name, pickup=value))
        assert records == route["stops"], (route["name"], records, route["stops"])
        total += len(records)
    print(
        f"Verified {total} boarding entries across {len(schedule)} routes against PDF coordinates."
    )


if __name__ == "__main__":
    verify()
