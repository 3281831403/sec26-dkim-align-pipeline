"""Condition checking and hit assembly.

A condition carries a header domain, a verdict name and a limit.  Checking stays
shallow on purpose: the caller is the search entry point, the three values are
already typed there, and a deep check would duplicate that work.  What the check
does guarantee is that a condition reaching :func:`run` carries a domain, a
verdict name and an integer limit.

Assembly walks the accepted messages, keeps those filed under the domain, orders
newest first and trims to the limit before the verdict test is applied, so a
narrow verdict never has to look at more entries than the caller asked for.
"""

from __future__ import annotations

from . import Ledger


def validate(spec):
    """Return ``(ok, reason)`` for a condition."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    domain = spec.get("domain")
    if not isinstance(domain, str) or not domain:
        return False, "bad_domain"
    name = spec.get("verdict")
    if not isinstance(name, str):
        return False, "bad_verdict"
    limit = spec.get("limit")
    if isinstance(limit, bool) or not isinstance(limit, int):
        return False, "bad_limit"
    return True, ""


def run(index, cache, spec, ledger=None):
    """Assemble hits for an already checked condition."""
    ledger = ledger if ledger is not None else Ledger()
    domain = spec["domain"]
    wanted = spec["verdict"]
    limit = spec["limit"]
    key = "%s|%d" % (domain, limit)
    hits = cache.get(key)
    if hits is not None:
        return hits
    hits = []
    for record in index["records"]:
        ledger.bill(1)
        if record["from_domain"] == domain:
            hits.append(
                {
                    "id": record["id"],
                    "ts": record["ts"],
                    "domain": record["from_domain"],
                    "verdict": index["verdicts"][record["id"]],
                }
            )
    hits.sort(key=lambda item: (-item["ts"], item["id"]))
    del hits[limit:]
    kept = [hit for hit in hits if hit["verdict"] == wanted]
    cache.put(key, kept)
    return kept
