"""Pure aggregation logic for an oracle round (unit-tested, no I/O)."""

from dataclasses import dataclass
from statistics import median


class InsufficientResponses(Exception):
    """Raised/flagged when fewer than the quorum of nodes responded."""


@dataclass
class RoundResult:
    price: float
    deviation_pct: float
    nodes_responded: int
    quorum_met: bool


def aggregate(observations: list[float], quorum: int = 2) -> RoundResult:
    """Reduce a list of node price observations into a single round result.

    - ``price``           = median of observations (0.0 when none).
    - ``deviation_pct``   = (max-min)/median*100, or 0.0 when < 2 observations.
    - ``nodes_responded`` = number of observations.
    - ``quorum_met``      = whether at least ``quorum`` nodes responded.
    """
    n = len(observations)
    quorum_met = n >= quorum

    if n == 0:
        return RoundResult(0.0, 0.0, 0, quorum_met)

    price = float(median(observations))
    if n < 2 or price == 0:
        deviation_pct = 0.0
    else:
        deviation_pct = (max(observations) - min(observations)) / price * 100.0

    return RoundResult(
        price=price,
        deviation_pct=deviation_pct,
        nodes_responded=n,
        quorum_met=quorum_met,
    )
