"""Print the current value of every counted target next to its threshold.

Run from the repository root::

    python tools/bench.py

The batch is generated here, so the numbers move only when the implementation
moves.  Every line is one target: current value, comparison, threshold, verdict.
"""

from __future__ import annotations

import gc
import random
import re
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dkimalign import Ledger, cache, index, pipeline, query  # noqa: E402

DOMAINS = ("acme.example", "bank.example", "bulk.example", "edu.example",
           "gov.example", "mail.example", "news.example", "shop.example")
SUBS = ("mail", "news", "billing", "alerts")
OTHER = ("evil.example", "other.example", "third.example")
RESULTS = ("pass", "fail")
VERDICTS = ("aligned", "unaligned", "broken")

CORPUS = 400
BATCH_BAD = 20
QUERIES = 40
CAPACITY = 8

LARGE_CORPUS = 4000
LARGE_BAD = 200
LARGE_QUERIES = 400

ACC_MIN = 0.95
ASK_MAX = 145
ASK_ONE_MAX = 31
WARM_MAX = 0.05
BYTES_MAX = 8410
INTAKE_MAX = 1218
LARGE_ASK_MAX = 1386
LARGE_MEMORY_MAX = 3129587
ACCEPTED_EXPECT = CORPUS - BATCH_BAD

STAMP_MIN = 1600000000
STAMP_MAX = 1900000000
_WHOLE = re.compile(r"-?[0-9]+\Z")
_DOMAIN = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+\Z")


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


def reference(lines):
    records = []
    for line in lines:
        parts = line.split(";")
        if len(parts) != 6:
            continue
        ts_text, from_domain, d_domain, body, header, size_text = parts
        if not _WHOLE.match(ts_text):
            continue
        ts = int(ts_text)
        if not STAMP_MIN <= ts <= STAMP_MAX:
            continue
        from_domain = from_domain.strip().lower()
        if len(from_domain) > 253 or not _DOMAIN.match(from_domain):
            continue
        d_domain = d_domain.strip().lower()
        if len(d_domain) > 253 or not _DOMAIN.match(d_domain):
            continue
        body = body.strip().lower()
        header = header.strip().lower()
        if body not in RESULTS or header not in RESULTS:
            continue
        if not _WHOLE.match(size_text):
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


def make_specs(seed, n, limit=5):
    rng = random.Random(seed)
    return [{"domain": rng.choice(DOMAINS),
             "verdict": rng.choice(VERDICTS),
             "limit": limit} for _ in range(n)]


def f1(got, want):
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def batch_with_rejects(seed, total, bad):
    good = make_lines(seed, total - bad)
    half = len(good) // 2
    noisy = bad_lines() * (bad // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def rows():
    out = []
    random.seed(20261119)
    lines = batch_with_rejects(21, CORPUS, BATCH_BAD)
    reference_records = reference(lines)

    intake = Ledger()
    state = pipeline.build(lines, capacity=CAPACITY, ledger=intake)
    out.append(("ingest+build units", intake.spent, "<=", INTAKE_MAX))

    report = pipeline.summarize(state)
    out.append(("accepted count", report["intake_ok"], "==", ACCEPTED_EXPECT))

    data = index.serialize(state["index"])
    out.append(("serialized bytes", len(data), "<=", BYTES_MAX))

    specs = make_specs(31, QUERIES)
    scores = [f1(pipeline.search(state, spec)["hits"], reference_hits(reference_records, spec))
              for spec in specs]
    out.append(("mean f1", round(sum(scores) / len(scores), 4), ">=", ACC_MIN))

    state2 = pipeline.build(lines, capacity=CAPACITY)
    for spec in specs:
        pipeline.search(state2, spec)
    out.append(("query units (40)", state2["ledger"].spent, "<=", ASK_MAX))

    state3 = pipeline.build(lines, capacity=CAPACITY)
    for spec in make_specs(32, QUERIES, limit=1):
        pipeline.search(state3, spec)
    out.append(("query units (limit 1)", state3["ledger"].spent, "<=", ASK_ONE_MAX))

    large_lines = batch_with_rejects(71, LARGE_CORPUS, LARGE_BAD)
    large_reference = reference(large_lines)
    large_state = pipeline.build(large_lines, capacity=CAPACITY)
    large_specs = make_specs(201, LARGE_QUERIES)
    large_scores = [f1(pipeline.search(large_state, spec)["hits"],
                       reference_hits(large_reference, spec)) for spec in large_specs]
    out.append(("10x mean f1", round(sum(large_scores) / len(large_scores), 4), ">=", ACC_MIN))
    out.append(("10x query units", large_state["ledger"].spent, "<=", LARGE_ASK_MAX))

    memory_lines = batch_with_rejects(72, LARGE_CORPUS, LARGE_BAD)
    memory_specs = make_specs(202, LARGE_QUERIES)
    gc.collect()
    tracemalloc.start()
    memory_state = pipeline.build(memory_lines, capacity=CAPACITY)
    for spec in memory_specs[:100]:
        pipeline.search(memory_state, spec)
    payload = index.serialize(memory_state["index"])
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out.append(("10x peak memory", peak, "<=", LARGE_MEMORY_MAX))

    state4 = pipeline.build(lines, capacity=CAPACITY)
    warm_specs = [{"domain": DOMAINS[position % len(DOMAINS)],
                   "verdict": VERDICTS[position % len(VERDICTS)],
                   "limit": 5} for position in range(8)]
    before = state4["ledger"].spent
    first = [pipeline.search(state4, spec)["hits"] for spec in warm_specs]
    first_cost = state4["ledger"].spent - before
    before = state4["ledger"].spent
    second = [pipeline.search(state4, spec)["hits"] for spec in warm_specs]
    second_cost = state4["ledger"].spent - before
    ratio = 1.0 if not first_cost else second_cost / first_cost
    out.append(("warm/cold units ratio", round(ratio, 3), "<=", WARM_MAX))
    out.append(("warm answers wrong",
                sum(1 for spec, hits in zip(warm_specs, second)
                    if f1(hits, reference_hits(reference_records, spec)) < 1.0), "==", 0))

    cold = pipeline.build(lines, capacity=CAPACITY)
    mismatches = 0
    for spec in specs[:12]:
        want = reference_hits(reference_records, spec)
        first_hits = pipeline.search(cold, spec)["hits"]
        second_hits = pipeline.search(cold, spec)["hits"]
        if first_hits != second_hits or f1(first_hits, want) < 1.0:
            mismatches += 1
    out.append(("consistency mismatches", mismatches, "==", 0))

    malformed_state = pipeline.build(bad_lines())
    bad_report = pipeline.summarize(malformed_state)
    out.append(("malformed rejected", bad_report["intake_bad"], "==", 10))

    probe = pipeline.build(make_lines(22, 80), capacity=CAPACITY)
    snapshot = (pipeline.text(probe), index.serialize(probe["index"]))
    leaked = 0
    for spec in (
        {"domain": "ACME.EXAMPLE", "verdict": "aligned", "limit": 5},
        {"domain": "acme.example", "verdict": "trusted", "limit": 5},
        {"domain": "acme.example", "verdict": "aligned", "limit": 0},
        {"domain": "acme.example", "verdict": "aligned", "limit": 51},
        {"domain": "acme.example", "verdict": "aligned", "limit": True},
        {"domain": "", "verdict": "aligned", "limit": 5},
        {"domain": 7, "verdict": "aligned", "limit": 5},
        {"domain": "acme.example", "limit": 5},
        {"domain": "acme.example", "verdict": "aligned"},
        {"domain": "acme.example", "verdict": "aligned", "limit": 5, "extra": 1},
        "not a condition",
    ):
        try:
            answer = pipeline.search(probe, spec)
            if answer.get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    if (pipeline.text(probe), index.serialize(probe["index"])) != snapshot:
        leaked += 1
    out.append(("bad requests accepted", leaked, "==", 0))

    one = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    two = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    out.append(("identical bytes", 1 if index.serialize(one["index"]) == index.serialize(two["index"]) else 0, "==", 1))
    out.append(("identical summary", 1 if pipeline.text(one) == pipeline.text(two) else 0, "==", 1))
    return out


def main():
    print("%-24s %14s %5s %-10s %s" % ("target", "value", "", "threshold", "verdict"))
    failures = 0
    try:
        measured = rows()
    except Exception as exc:  # pragma: no cover - the initial build can raise
        print("measurement failed: %r" % (exc,))
        return 1
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        print("%-24s %14s %5s %-10s %s" % (name, value, "", op + " " + str(limit), "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
