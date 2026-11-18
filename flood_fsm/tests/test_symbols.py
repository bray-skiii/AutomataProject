"""
Unit tests for symbol generation, priority rules, and input boundaries.
"""

import pytest
from flood_fsm.application.symbols import InputValidationError, SymbolGenerator
from flood_fsm.data.loader import load_all_configs


@pytest.fixture
def config():
    return load_all_configs()


@pytest.fixture
def generator(config):
    return SymbolGenerator(config.thresholds)


def test_first_reading_rules(generator):
    """First reading below 15m is D; >=15m classified by level (L1, L2, L3)."""
    # Below 15m
    assert generator.classify_reading(14.2, None).symbol == "D"
    assert generator.classify_reading(0.0, None).symbol == "D"
    assert generator.classify_reading(14.99, None).symbol == "D"

    # Preparation range [15.0, 16.0)
    assert generator.classify_reading(15.0, None).symbol == "L1"
    assert generator.classify_reading(15.9, None).symbol == "L1"

    # Critical range [16.0, 18.0)
    assert generator.classify_reading(16.0, None).symbol == "L2"
    assert generator.classify_reading(17.9, None).symbol == "L2"

    # Forced range >= 18.0
    assert generator.classify_reading(18.0, None).symbol == "L3"
    assert generator.classify_reading(22.5, None).symbol == "L3"


def test_below_prep_rising_vs_falling(generator):
    """Below 15m: L0 when rising (h > prev), D when steady or falling (h <= prev)."""
    # Rising
    res = generator.classify_reading(14.6, 14.2)
    assert res.symbol == "L0"
    assert res.character == "a"
    assert res.rate == pytest.approx(0.4)

    # Falling
    res = generator.classify_reading(14.0, 14.5)
    assert res.symbol == "D"
    assert res.character == "s"
    assert res.rate == pytest.approx(-0.5)

    # Steady
    res = generator.classify_reading(14.0, 14.0)
    assert res.symbol == "D"
    assert res.character == "s"
    assert res.rate == pytest.approx(0.0)


def test_rapid_rise_threshold_exact(generator):
    """Rate exactly 0.5 within [15.0, 18.0) must produce R."""
    # Exactly +0.5 m/min
    res = generator.classify_reading(15.5, 15.0)
    assert res.symbol == "R"
    assert res.character == "r"
    assert res.rate == pytest.approx(0.5)

    # Just below +0.5 (0.49)
    res_below = generator.classify_reading(15.49, 15.0)
    assert res_below.symbol == "L1"


def test_priority_hierarchy_l3_over_r(generator):
    """L3 (h >= 18) takes precedence over rapid rise R even if rate >= 0.5."""
    # Rise of 2.0 m into >= 18.0 m
    res = generator.classify_reading(18.2, 16.2)
    assert res.symbol == "L3"
    assert res.character == "d"


def test_priority_hierarchy_r_over_l2_and_l1(generator):
    """R takes precedence over L2 and L1 within [15.0, 18.0) when rate >= 0.5."""
    # Critical range with rapid rise -> R, not L2
    res_crit_surge = generator.classify_reading(16.8, 16.1)  # rate +0.7
    assert res_crit_surge.symbol == "R"

    # Critical range with gentle rise -> L2
    res_crit_gentle = generator.classify_reading(16.4, 16.1)  # rate +0.3
    assert res_crit_gentle.symbol == "L2"

    # Prep range with rapid rise -> R, not L1
    res_prep_surge = generator.classify_reading(15.7, 15.1)  # rate +0.6
    assert res_prep_surge.symbol == "R"

    # Prep range with gentle rise -> L1
    res_prep_gentle = generator.classify_reading(15.4, 15.1)  # rate +0.3
    assert res_prep_gentle.symbol == "L1"


def test_exact_threshold_boundaries(generator):
    """Verify exact edge thresholds: 15.0, 16.0, 18.0."""
    # 15.0 with previous 14.8 (rate +0.2 < 0.5) -> L1
    assert generator.classify_reading(15.0, 14.8).symbol == "L1"

    # 16.0 with previous 15.8 (rate +0.2 < 0.5) -> L2
    assert generator.classify_reading(16.0, 15.8).symbol == "L2"

    # 18.0 with previous 17.8 (rate +0.2 < 0.5) -> L3
    assert generator.classify_reading(18.0, 17.8).symbol == "L3"


def test_input_validation_errors(generator):
    """Reject negative, excessive, or non-numeric inputs."""
    with pytest.raises(InputValidationError):
        generator.validate_reading(-0.1)

    with pytest.raises(InputValidationError):
        generator.validate_reading(30.1)

    with pytest.raises(InputValidationError):
        generator.validate_reading("invalid")  # type: ignore

