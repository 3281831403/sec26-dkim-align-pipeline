"""Intake for signature audit records.

One line per signed message, six semicolon separated segments:
``ts;from_domain;d_domain;body;header;size``.  The collector already drops most
junk upstream, so intake stays forgiving: a line that carries at least six
segments is kept and anything after the sixth is ignored, and a length that
parses is accepted as it stands.
"""

from __future__ import annotations

import re

from . import Ledger

RESULTS = ("pass", "fail")

_DOMAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}\Z")


def parse(lines, ledger=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order from 0.
    """
    ledger = ledger if ledger is not None else Ledger()
    records = []
    reasons = {}
    for line in lines:
        ledger.bill(3)
        parts = line.split(";")
        if len(parts) < 6:
            reasons["bad_fields"] = reasons.get("bad_fields", 0) + 1
            continue
        ledger.bill(6)
        ts_text, from_domain, d_domain, body, header, size_text = parts[:6]
        try:
            ts = int(ts_text)
        except ValueError:
            reasons["bad_stamp"] = reasons.get("bad_stamp", 0) + 1
            continue
        if not _DOMAIN.match(from_domain):
            reasons["bad_from"] = reasons.get("bad_from", 0) + 1
            continue
        if not _DOMAIN.match(d_domain):
            reasons["bad_d"] = reasons.get("bad_d", 0) + 1
            continue
        if body not in RESULTS or header not in RESULTS:
            reasons["bad_result"] = reasons.get("bad_result", 0) + 1
            continue
        try:
            size = int(size_text)
        except ValueError:
            reasons["bad_size"] = reasons.get("bad_size", 0) + 1
            continue
        records.append(
            {
                "id": len(records),
                "ts": ts,
                "from_domain": from_domain,
                "d_domain": d_domain,
                "body": body,
                "header": header,
                "size": size,
            }
        )
    return records, reasons
