"""The common format for every finding the system shows an officer.

Design rule (DECISIONS D-005): each flag states WHAT was found, in plain language, HOW SURE we
are, WHICH component found it (physics / rules / ML), and the EVIDENCE (numbers, image regions)
so an officer can check it rather than take it on trust.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}


@dataclass
class Flag:
    code: str                      # stable machine code, e.g. "WEIGHT_EXCESS"
    severity: str                  # info | low | medium | high
    source: str                    # physics | rules | ml | rules+ml (a rule that combines both)
    title: str                     # short headline for the UI card
    explanation: str               # one or two plain-language sentences
    evidence: dict = field(default_factory=dict)        # numbers the officer can verify
    regions: list[list[int]] = field(default_factory=list)  # [y0, y1, x0, x1] boxes on the scan

    def to_dict(self) -> dict:
        return asdict(self)


def sort_flags(flags: list[Flag]) -> list[Flag]:
    return sorted(flags, key=lambda f: -SEVERITY_ORDER[f.severity])
