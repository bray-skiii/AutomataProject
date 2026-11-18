"""
Unit tests for exhaustive 63-pair transition coverage.
Compares machine.json transitions against an independent hardcoded ground truth from Section 3.4.
"""

import pytest
from flood_fsm.application.fsm import MooreMachine
from flood_fsm.data.loader import load_all_configs

# Independent ground-truth reference table directly from specification Section 3.4
# (where "-" is expanded to self-loop)
EXPECTED_DELTA_MATRIX = {
    "Normal": {
        "L0": "Normal",
        "L1": "Prep",
        "L2": "Evac",
        "L3": "Forced",
        "R": "Surge",
        "D": "Normal",
        "T": "Normal",
    },
    "Prep": {
        "L0": "PrepClear",
        "L1": "Prep",
        "L2": "Evac",
        "L3": "Forced",
        "R": "Surge",
        "D": "PrepClear",
        "T": "Prep",
    },
    "PrepClear": {
        "L0": "PrepClear",
        "L1": "Prep",
        "L2": "Evac",
        "L3": "Forced",
        "R": "Surge",
        "D": "Normal",
        "T": "PrepClear",
    },
    "Surge": {
        "L0": "Surge",
        "L1": "Surge",
        "L2": "Surge",
        "L3": "Forced",
        "R": "Surge",
        "D": "Surge",
        "T": "Silenced",
    },
    "Evac": {
        "L0": "Evac",
        "L1": "Evac",
        "L2": "Evac",
        "L3": "Forced",
        "R": "Evac",
        "D": "Evac",
        "T": "Silenced",
    },
    "Silenced": {
        "L0": "Recovery",
        "L1": "Recovery",
        "L2": "Silenced",
        "L3": "Forced",
        "R": "Surge",
        "D": "Recovery",
        "T": "Silenced",
    },
    "Forced": {
        "L0": "Recovery",
        "L1": "Recovery",
        "L2": "Silenced",
        "L3": "Forced",
        "R": "Forced",
        "D": "Recovery",
        "T": "Forced",
    },
    "Recovery": {
        "L0": "Recovery",
        "L1": "Recovery",
        "L2": "Silenced",
        "L3": "Forced",
        "R": "Surge",
        "D": "Clearing",
        "T": "Recovery",
    },
    "Clearing": {
        "L0": "Recovery",
        "L1": "Recovery",
        "L2": "Silenced",
        "L3": "Forced",
        "R": "Surge",
        "D": "Normal",
        "T": "Clearing",
    },
}

EXPECTED_OUTPUTS = {
    "Normal": "MONITOR",
    "Prep": "ADVISE",
    "PrepClear": "ADVISE",
    "Surge": "SURGE",
    "Evac": "ALARM",
    "Silenced": "SILENT",
    "Forced": "FORCED",
    "Recovery": "HOLD",
    "Clearing": "HOLD",
}


@pytest.fixture
def config():
    return load_all_configs()


def test_matrix_matches_specification(config):
    """Verify machine.json exactly matches the specification table for all 63 pairs."""
    loaded_transitions = config.machine.transitions

    all_states = [
        "Normal", "Prep", "PrepClear", "Surge", "Evac",
        "Silenced", "Forced", "Recovery", "Clearing"
    ]
    all_symbols = ["L0", "L1", "L2", "L3", "R", "D", "T"]

    assert len(all_states) == 9
    assert len(all_symbols) == 7

    for state in all_states:
        for sym in all_symbols:
            expected_next = EXPECTED_DELTA_MATRIX[state][sym]
            actual_next = loaded_transitions[state][sym]
            assert actual_next == expected_next, (
                f"Mismatch for pair ({state}, {sym}): expected {expected_next}, got {actual_next}"
            )


def test_all_63_pairs_live_execution(config):
    """Walk every one of the 63 state x symbol pairs in live MooreMachine execution."""
    symbol_to_char = config.thresholds.symbol_to_character

    for state, row in EXPECTED_DELTA_MATRIX.items():
        for sym, expected_next in row.items():
            # Create fresh machine instance set to the 'from' state
            mach = MooreMachine(config.machine, symbol_to_char)
            mach.current_state = state

            res = mach.step(sym)
            assert res.from_state == state
            assert res.symbol == sym
            assert res.to_state == expected_next
            assert res.output == EXPECTED_OUTPUTS[expected_next]


def test_state_output_mappings(config):
    """Verify output lambda(q) for every state matches specification Section 3.2."""
    for state, expected_out in EXPECTED_OUTPUTS.items():
        assert config.machine.state_outputs[state] == expected_out

