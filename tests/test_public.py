"""Public checks for the signature alignment pipeline.

The batch is generated here, so a failure is reproducible.  Nothing here
measures a budget; these checks pin the contract the counted targets rest on:
what a batch reports about itself, what a hit looks like, that a signing domain
under the header domain counts as aligned, that a malformed line never reaches
the payload list, and that the run summary carries every fixed entry.
"""

from __future__ import annotations

import json
import random

from dkimalign import pipeline

DOMAINS = ("acme.example", "bank.example", "bulk.example", "edu.example",
           "gov.example", "mail.example", "news.example", "shop.example")
SUBS = ("mail", "news", "billing", "alerts")
OTHER = ("evil.example", "other.example", "third.example")
RESULTS = ("pass", "fail")
VERDICTS = ("aligned", "unaligned", "broken")

EXPECTED_FIELDS = {
    "intake_ok", "intake_bad", "bad_reasons", "kept", "domain_count",
    "asked", "found", "cached", "missed", "busiest_domains", "schema",
}

STAMP_MIN = 1600000000
STAMP_MAX = 1900000000


def make_lines(seed, n):
    rng = random.Random(seed)
    stamp = 1700000000
    lines = []
    for _ in range(n):
        stamp += rng.randint(9, 37)
        from_domain = rng.choice(DOMAINS)
        roll = rng.random()
        if roll < 0.30:
            d_domain = rng.choice(SUBS) + "." + from_domain
        elif roll < 0.45:
            d_domain = rng.choice(OTHER)
        else:
            d_domain = from_domain
        body = rng.choices(RESULTS, weights=(0.70, 0.30))[0]
        header = rng.choices(RESULTS, weights=(0.75, 0.25))[0]
        size = rng.choice((512, 997, 1024, 1536, 2048))
        if rng.random() < 0.15:
            from_domain = from_domain.upper()
        if rng.random() < 0.10:
            d_domain = d_domain.upper()
        if rng.random() < 0.12:
            body = body.upper()
        if rng.random() < 0.12:
            header = header.upper()
        lines.append("%d;%s;%s;%s;%s;%d" % (stamp, from_domain, d_domain, body, header, size))
    return lines


def bad_lines():
    """Ten malformed lines, one or more per refusal reason."""
    return [
        "not-an-audit-line",
        "1700000000;acme.example;acme.example;pass;pass",
        "1700000000;acme.example;acme.example;pass;pass;1024;extra",
        "170000000;acme.example;acme.example;pass;pass;1024",
        "1550000000;acme.example;acme.example;pass;pass;1024",
        "1700000000;acme..example;acme.example;pass;pass;1024",
        "1700000000;acme.example;acme..example;pass;pass;1024",
        "1700000000;acme.example;acme.example;maybe;pass;1024",
        "1700000000;acme.example;acme.example;pass;pass;4096",
        "1700000000;acme.example;acme.example;pass;pass; 1024",
    ]


def malformed_7():
    """Seven malformed lines, one per refusal reason."""
    return [
        "broken",
        "1700000000;acme.example;acme.example;pass;pass;1024;extra",
        "1550000000;acme.example;acme.example;pass;pass;1024",
        "1700000000;acme..example;acme.example;pass;pass;1024",
        "1700000000;acme.example;acme..example;pass;pass;1024",
        "1700000000;acme.example;acme.example;pass;maybe;1024",
        "1700000000;acme.example;acme.example;pass;pass;4096",
    ]


def reference(lines):
    """Independent reading of a batch, used as ground truth."""
    import re

    word = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+\Z")
    whole = re.compile(r"-?[0-9]+\Z")
    records = []
    for line in lines:
        parts = line.split(";")
        if len(parts) != 6:
            continue
        ts_text, from_domain, d_domain, body, header, size_text = parts
        if not whole.match(ts_text):
            continue
        ts = int(ts_text)
        if not STAMP_MIN <= ts <= STAMP_MAX:
            continue
        from_domain = from_domain.strip().lower()
        if len(from_domain) > 253 or not word.match(from_domain):
            continue
        d_domain = d_domain.strip().lower()
        if len(d_domain) > 253 or not word.match(d_domain):
            continue
        body = body.strip().lower()
        header = header.strip().lower()
        if body not in RESULTS or header not in RESULTS:
            continue
        if not whole.match(size_text):
            continue
        size = int(size_text)
        if not 1 <= size <= 2048:
            continue
        records.append({"id": len(records), "ts": ts, "from_domain": from_domain,
                        "d_domain": d_domain, "body": body, "header": header,
                        "size": size})
    return records


def aligned(from_domain, d_domain):
    if from_domain == d_domain:
        return True
    return d_domain.endswith("." + from_domain) or from_domain.endswith("." + d_domain)


def verdict(record):
    if record["body"] != "pass" or record["header"] != "pass":
        return "broken"
    if aligned(record["from_domain"], record["d_domain"]):
        return "aligned"
    return "unaligned"


def reference_hits(records, spec):
    wanted = [record for record in records
              if record["from_domain"] == spec["domain"]
              and verdict(record) == spec["verdict"]]
    wanted.sort(key=lambda record: (-record["ts"], record["id"]))
    return [{"id": record["id"], "ts": record["ts"], "domain": record["from_domain"],
             "verdict": spec["verdict"]} for record in wanted[: spec["limit"]]]


def busiest_domain(records):
    counts = {}
    for record in records:
        counts[record["from_domain"]] = counts.get(record["from_domain"], 0) + 1
    return max(sorted(counts), key=lambda name: counts[name])


def test_batch_counts_clean_and_malformed():
    lines = make_lines(11, 46) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["intake_ok"] == 46
    assert report["intake_bad"] == 10
    assert report["kept"] == 46
    assert sum(report["bad_reasons"].values()) == 10


def test_hit_shape_and_order():
    lines = make_lines(12, 220)
    records = reference(lines)
    state = pipeline.build(lines)
    domain = busiest_domain(records)
    spec = {"domain": domain, "verdict": "unaligned", "limit": 5}
    answer = pipeline.search(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    assert isinstance(hits, list)
    for hit in hits:
        assert set(hit) == {"id", "ts", "domain", "verdict"}
        assert isinstance(hit["id"], int) and not isinstance(hit["id"], bool)
        assert hit["domain"] == domain
        assert hit["verdict"] == "unaligned"
    assert hits == reference_hits(records, spec)


def test_subdomain_signature_counts_as_aligned():
    lines = ["1700000100;acme.example;mail.acme.example;pass;pass;1024",
             "1700000200;acme.example;acme.example;pass;pass;1024",
             "1700000300;mail.acme.example;acme.example;pass;pass;1024",
             "1700000400;acme.example;eviledge.example;pass;pass;1024"]
    records = reference(lines)
    state = pipeline.build(lines)
    assert pipeline.search(state, {"domain": "acme.example", "verdict": "aligned", "limit": 5})["hits"] == reference_hits(
        records, {"domain": "acme.example", "verdict": "aligned", "limit": 5})
    assert pipeline.search(state, {"domain": "acme.example", "verdict": "unaligned", "limit": 5})["hits"] == reference_hits(
        records, {"domain": "acme.example", "verdict": "unaligned", "limit": 5})


def test_malformed_lines_do_not_reach_payload():
    good = make_lines(14, 24)
    lines = good[:12] + malformed_7() + good[12:]
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["intake_ok"] == 24
    assert report["intake_bad"] == 7
    assert report["kept"] == 24
    assert sum(report["bad_reasons"].values()) == 7


def test_summary_schema_complete():
    lines = make_lines(15, 60)
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["schema"] == "2"
    assert report["intake_ok"] == 60
    assert isinstance(report["busiest_domains"], list)
    assert len(report["busiest_domains"]) <= 3
    rendered = pipeline.text(state)
    assert json.loads(rendered)["intake_ok"] == 60
