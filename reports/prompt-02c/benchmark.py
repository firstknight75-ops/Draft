"""Measure in-store dependency traversal using real recommendations."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from rc3.independent.reconciliation import dependencies
from rc3.independent.store import Brain

with TemporaryDirectory() as temp:
    brain = Brain(Path(temp), {"op": "operator"}, initialize=True, company="ACME")
    try:
        def ingest(product):
            row = {"company": "ACME", "product": product, "day": "2026-12-11", "on_hand": "2",
                   "average_daily_demand": "1", "demand_sd_daily": "0", "lead_time_days": "1"}
            return brain.ingest("op", "inventory", "fixture", [row],
                                {field: field for field in row}, "2026-12-12")["records"][0]["id"]

        root = ingest("ROOT")
        expected = {brain.recommend("op", root)["decision_id"] for _ in range(2)}
        count = 2
        for total in (10, 100, 500):
            for product in range(count, total):
                brain.recommend("op", ingest(f"P{product}"))
            count = total
            samples = []
            with brain.db.transaction() as conn:
                for _ in range(21):
                    start = perf_counter()
                    actual = {row["object_id"] for row in dependencies(conn, [root])}
                    samples.append((perf_counter() - start) * 1000)
                    assert actual == expected
                evidence = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
            print(f"decisions={total} evidence_stored={evidence} known_root=1 expected_edges=2 "
                  f"discovered_edges={len(actual)} expected_impacts=2 detected_impacts={len(expected & actual)} "
                  f"missed={len(expected - actual)} median_ms={median(samples):.3f}")
    finally:
        brain.db.close()
