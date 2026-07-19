import random

from app.pricing import next_price, should_fault


def test_next_price_stays_within_10_percent_bounds():
    """A seeded random walk must never step more than +/-10% per tick."""
    rng = random.Random(7)
    prev = 2000.0
    for _ in range(5000):
        p = next_price(prev, rng)
        assert prev * 0.9 <= p <= prev * 1.1
        prev = p


def test_should_fault_boundary_logic():
    # rate=1.0 always faults (any draw < 1.0)
    assert should_fault(1.0, 0.99) is True
    # rate=0.0 never faults
    assert should_fault(0.0, 0.5) is False
    assert should_fault(0.0, 0.0) is False
    # rate=0.3 threshold
    assert should_fault(0.3, 0.29) is True
    assert should_fault(0.3, 0.31) is False
    # exact boundary: draw == rate is NOT a fault (strict <)
    assert should_fault(0.3, 0.30) is False


def test_should_fault_is_statistically_calibrated():
    """Seed ONE Random(42); ~30% of 2000 draws should fault."""
    rng = random.Random(42)
    faults = sum(1 for _ in range(2000) if should_fault(0.3, rng.random()))
    assert 540 <= faults <= 660, f"expected ~600 faults, got {faults}"
