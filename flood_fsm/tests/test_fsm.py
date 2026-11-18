"""
Unit tests for MooreMachine core: totality, determinism, validation, and JFLAP export.
"""

import xml.etree.ElementTree as ET
import pytest
from flood_fsm.application.fsm import FSMExecutionError, MooreMachine
from flood_fsm.data.loader import (
    DataValidationError,
    load_all_configs,
    validate_machine_totality_and_determinism,
)


@pytest.fixture
def config():
    return load_all_configs()


@pytest.fixture
def machine(config):
    return MooreMachine(config.machine, config.thresholds.symbol_to_character)


def test_machine_initial_state(machine):
    """Machine starts in Normal state with MONITOR output."""
    assert machine.current_state == "Normal"
    assert machine.current_output == "MONITOR"
    assert machine.step_count == 0
    assert machine.get_input_string() == ""
    assert machine.get_jflap_string() == ""
    assert machine.get_output_string() == ""


def test_valid_machine_totality_and_determinism(machine):
    """Loaded production machine must be completely total and deterministic."""
    is_valid, errors = machine.verify_totality_and_determinism()
    assert is_valid is True
    assert len(errors) == 0


def test_deliberately_broken_machine_missing_transition(config):
    """A transition table with missing pairs must fail validation."""
    broken_transitions = {k: dict(v) for k, v in config.machine.transitions.items()}
    # Remove transition for Normal, L1
    del broken_transitions["Normal"]["L1"]

    is_valid, errors = validate_machine_totality_and_determinism(
        states=config.machine.states,
        alphabet=config.machine.alphabet,
        transitions=broken_transitions,
        outputs=config.machine.outputs,
        state_outputs=config.machine.state_outputs,
        start_state=config.machine.start_state,
    )
    assert is_valid is False
    assert any("Missing transition" in err and "Normal" in err and "L1" in err for err in errors)


def test_deliberately_broken_machine_invalid_target(config):
    """Target state not in Q must fail validation."""
    broken_transitions = {k: dict(v) for k, v in config.machine.transitions.items()}
    broken_transitions["Normal"]["L1"] = "NonExistentState"

    is_valid, errors = validate_machine_totality_and_determinism(
        states=config.machine.states,
        alphabet=config.machine.alphabet,
        transitions=broken_transitions,
        outputs=config.machine.outputs,
        state_outputs=config.machine.state_outputs,
        start_state=config.machine.start_state,
    )
    assert is_valid is False
    assert any("NonExistentState" in err for err in errors)


def test_deliberately_broken_machine_invalid_start_state(config):
    """Start state not in Q must fail validation."""
    is_valid, errors = validate_machine_totality_and_determinism(
        states=config.machine.states,
        alphabet=config.machine.alphabet,
        transitions=config.machine.transitions,
        outputs=config.machine.outputs,
        state_outputs=config.machine.state_outputs,
        start_state="UnknownStart",
    )
    assert is_valid is False
    assert any("UnknownStart" in err for err in errors)


def test_invalid_symbol_rejection(machine):
    """Feeding an undefined symbol raises FSMExecutionError."""
    with pytest.raises(FSMExecutionError):
        machine.step("INVALID_SYM")


def test_jflap_xml_export_validity(machine):
    """JFLAP XML export should be valid XML with 9 states and 63 transitions."""
    xml_str = machine.export_to_jflap_xml()
    assert xml_str.startswith("<?xml")
    
    root = ET.fromstring(xml_str)
    assert root.tag == "structure"
    type_elem = root.find("type")
    assert type_elem is not None and type_elem.text == "moore"

    automaton = root.find("automaton")
    assert automaton is not None

    states = automaton.findall("state")
    assert len(states) == 9

    # Verify initial state tag exists on Normal
    normal_state = [s for s in states if s.get("name") == "Normal"][0]
    assert normal_state.find("initial") is not None
    assert normal_state.find("output").text == "MONITOR"

    transitions = automaton.findall("transition")
    assert len(transitions) == 63  # 9 states * 7 symbols = 63 total transitions


def test_reset_functionality(machine):
    """Resetting restores initial state and clears histories."""
    machine.step("L1")
    machine.step("R")
    assert machine.current_state == "Surge"
    assert machine.step_count == 2

    machine.reset()
    assert machine.current_state == "Normal"
    assert machine.current_output == "MONITOR"
    assert machine.step_count == 0
    assert machine.get_input_string() == ""
    assert machine.get_jflap_string() == ""
    assert machine.get_output_string() == ""
