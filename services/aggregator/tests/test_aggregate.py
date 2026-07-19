import pytest

from app.aggregate import InsufficientResponses, RoundResult, aggregate


def test_price_is_the_median():
    result = aggregate([10.0, 20.0, 30.0])
    assert isinstance(result, RoundResult)
    assert result.price == 20.0


def test_median_of_even_count():
    assert aggregate([10.0, 20.0, 30.0, 40.0]).price == 25.0


def test_deviation_pct():
    # (max-min)/median*100 = (102-98)/100*100 = 4.0
    result = aggregate([98.0, 100.0, 102.0])
    assert result.deviation_pct == pytest.approx(4.0)


def test_deviation_is_zero_with_fewer_than_two_obs():
    assert aggregate([100.0]).deviation_pct == 0.0


def test_nodes_responded_counts_observations():
    assert aggregate([1.0, 2.0, 3.0, 4.0]).nodes_responded == 4
    assert aggregate([1.0]).nodes_responded == 1


def test_quorum_met_when_enough_nodes():
    result = aggregate([10.0, 20.0], quorum=2)
    assert result.quorum_met is True


def test_below_quorum_is_flagged():
    result = aggregate([10.0], quorum=2)
    assert result.quorum_met is False
    assert result.nodes_responded == 1


def test_insufficient_responses_is_importable_exception():
    # The exception type exists for callers that prefer to raise on no-quorum.
    assert issubclass(InsufficientResponses, Exception)
