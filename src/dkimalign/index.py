"""Domain postings and verdict resolution.

Every accepted message is filed under its header domain when the index is built,
next to the verdict the auditor should record.  A domain lookup therefore
touches only that domain's messages.

Serialisation writes the whole structure as indented JSON.  It is easy to read
while the field names are still moving, and the build stamp helps when two dumps
have to be compared by hand.
"""

from __future__ import annotations

import json
import time

from . import Ledger

MAGIC = "DKA2"


def aligned(from_domain, d_domain):
    """Whether the signing domain is aligned with the header domain."""
    return from_domain == d_domain


def verdict(record):
    """Verdict an auditor records for one accepted message."""
    if record["body"] != "pass" and record["header"] != "pass":
        return "broken"
    if aligned(record["from_domain"], record["d_domain"]):
        return "aligned"
    return "unaligned"


def build(records, ledger=None):
    """Build the domain index; work is billed per record filed."""
    ledger = ledger if ledger is not None else Ledger()
    by_domain = {}
    verdicts = []
    for record in records:
        ledger.bill(2)
        verdicts.append(verdict(record))
        by_domain.setdefault(record["from_domain"], []).append(record["id"])
    return {
        "records": list(records),
        "verdicts": verdicts,
        "by_domain": by_domain,
        "domains": sorted(by_domain),
    }


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": MAGIC,
        "built_at": round(time.time(), 6),
        "records": index["records"],
        "verdicts": index["verdicts"],
        "postings": {name: list(ids) for name, ids in index["by_domain"].items()},
    }
    return json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != MAGIC:
        raise ValueError("unknown index payload")
    records = payload["records"]
    by_domain = {}
    for record in records:
        by_domain.setdefault(record["from_domain"], []).append(record["id"])
    return {
        "records": records,
        "verdicts": list(payload["verdicts"]),
        "by_domain": by_domain,
        "domains": sorted(by_domain),
    }
