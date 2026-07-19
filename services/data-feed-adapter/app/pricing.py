"""Pure pricing logic for the data-feed-adapter (unit-tested, no I/O)."""

import random


def next_price(prev: float, rng: random.Random) -> float:
    """Return the next price via a bounded +/-10% random walk.

    The result is always within [prev*0.9, prev*1.1].
    """
    factor = 1.0 + rng.uniform(-0.10, 0.10)
    return prev * factor


def should_fault(rate: float, draw: float) -> bool:
    """Pure fault decision: fault iff the random draw falls below the rate.

    Strict ``<`` so ``rate=0.0`` never faults and ``draw == rate`` is not a fault.
    """
    return draw < rate
