"""Run summary.

The summary is what most auditors look at, so it stays small and flat: the
intake counters, the request tally and the per domain histogram.  It is rendered
with a readable layout because it is pasted into tickets, and the wall clock
reading is kept so a slow run can be spotted without extra tooling.
"""

from __future__ import annotations

import json
import time


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    histogram = {}
    for record in state["records"]:
        histogram[record["from_domain"]] = histogram.get(record["from_domain"], 0) + 1
    return {
        "intake_ok": int(stats.get("accepted", 0)),
        "intake_bad": int(stats.get("rejected", 0)),
        "bad_reasons": dict(stats.get("reject_reasons", {})),
        "kept": int(stats.get("accepted", 0)) + int(stats.get("rejected", 0)),
        "asked": int(stats.get("requests", 0)),
        "found": int(stats.get("hits", 0)),
        "busiest": histogram,
        "schema": 2,
        "elapsed_ms": round(time.time() % 1000.0, 6),
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)
