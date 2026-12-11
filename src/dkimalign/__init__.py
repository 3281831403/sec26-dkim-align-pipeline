"""Signature alignment pipeline.

Stages exchange plain dicts.  The shapes below are the public contract::

    Record = {"id": int, "ts": int, "from_domain": str, "d_domain": str,
              "body": str, "header": str, "size": int}
    Hit    = {"id": int, "ts": int, "domain": str, "verdict": str}
    Spec   = {"domain": str, "verdict": str, "limit": int}

Verdict names are aligned, unaligned and broken.  Abstract work is counted by
the caller supplied Ledger object: a stage bills one unit per item it touches,
and no module keeps a module level counter, so accounting stays reproducible.
"""

__all__ = ["Ledger", "__version__"]

__version__ = "1"


class Ledger:
    """Accumulates abstract work units."""

    __slots__ = ("spent",)

    def __init__(self):
        self.spent = 0

    def bill(self, amount=1):
        amount = int(amount)
        if amount > 0:
            self.spent += amount

    def reset(self):
        self.spent = 0

    def __repr__(self):  # pragma: no cover - debugging aid
        return "Ledger(spent=%d)" % self.spent
