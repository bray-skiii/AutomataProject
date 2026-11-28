"""
Unit and integration tests for scenarios, including official sample run and automatic timer behavior.
"""

import pytest
from flood_fsm.application.simulator import FloodSimulator
from flood_fsm.data.loader import load_all_configs


@pytest.fixture
def config():
    return load_all_configs()


@pytest.fixture
def simulator(config):
    return FloodSimulator(config)


def test_official_sample_run_exact_match(simulator):
    """
    Verify Section 3.5 official benchmark sequence:
    Readings: 14.2, 14.6, 15.0, 15.6, 15.9, 16.3, 18.1, 17.4, 15.5, 14.8, 14.6
    Must produce exact 12-step trajectory, JFLAP string 'sabrtbcdcbss', and exact output string.
    """
    official_readings = [14.2, 14.6, 15.0, 15.6, 15.9, 16.3, 18.1, 17.4, 15.5, 14.8, 14.6]

    # Run all readings
    simulator.run_scenario(official_readings)

    # Expected step details from Table in Section 3.5:
    expected_steps = [
        # (step, time_str, reading, symbol, state, output)
        (1, "01:00", 14.2, "D", "Normal", "MONITOR"),
        (2, "02:00", 14.6, "L0", "Normal", "MONITOR"),
        (3, "03:00", 15.0, "L1", "Prep", "ADVISE"),
        (4, "04:00", 15.6, "R", "Surge", "SURGE"),
        (5, "04:30", None, "T", "Silenced", "SILENT"),
        (6, "05:00", 15.9, "L1", "Recovery", "HOLD"),
        (7, "06:00", 16.3, "L2", "Silenced", "SILENT"),
        (8, "07:00", 18.1, "L3", "Forced", "FORCED"),
        (9, "08:00", 17.4, "L2", "Silenced", "SILENT"),
        (10, "09:00", 15.5, "L1", "Recovery", "HOLD"),
        (11, "10:00", 14.8, "D", "Clearing", "HOLD"),
        (12, "11:00", 14.6, "D", "Normal", "MONITOR"),
    ]

    assert len(simulator.log_history) == 12

    for (step_num, time_str, reading_val, sym, state_val, out_val), log_item in zip(
        expected_steps, simulator.log_history
    ):
        assert log_item.step == step_num
        assert log_item.time_str == time_str
        if reading_val is None:
            assert log_item.reading is None
        else:
            assert log_item.reading == pytest.approx(reading_val)
        assert log_item.symbol == sym
        assert log_item.to_state == state_val
        assert log_item.output == out_val

    # Verify input string
    expected_input_string = "D L0 L1 R T L1 L2 L3 L2 L1 D D"
    assert simulator.fsm.get_input_string() == expected_input_string

    # Verify JFLAP single-character string
    expected_jflap_string = "sabrtbcdcbss"
    assert simulator.fsm.get_jflap_string() == expected_jflap_string

    # Verify output string
    expected_output_string = (
        "MONITOR MONITOR ADVISE SURGE SILENT HOLD SILENT FORCED SILENT HOLD HOLD MONITOR"
    )
    # Output string begins with step 0 MONITOR followed by 12 transitions
    # In table: step 1 to 12 outputs: MONITOR ADVISE SURGE SILENT HOLD SILENT FORCED SILENT HOLD HOLD MONITOR
    # With step 0 (initial): MONITOR MONITOR ADVISE SURGE SILENT HOLD SILENT FORCED SILENT HOLD HOLD MONITOR
    assert simulator.fsm.get_output_string() == expected_output_string


def test_automatic_timer_on_evac(simulator):
    """Entering Evac automatically generates a 30s timer event T to Silenced."""
    # Gentle rise to Evac: 14.0 -> 14.8 -> 15.2 -> 15.6 -> 16.0
    res = simulator.run_scenario([14.0, 14.8, 15.2, 15.6, 16.0])
    
    # 5 reading steps + 1 automatic timer step = 6 total events
    assert len(simulator.log_history) == 6
    evac_step = simulator.log_history[4]
    assert evac_step.symbol == "L2"
    assert evac_step.to_state == "Evac"
    assert evac_step.output == "ALARM"

    timer_step = simulator.log_history[5]
    assert timer_step.symbol == "T"
    assert timer_step.to_state == "Silenced"
    assert timer_step.output == "SILENT"
    assert timer_step.is_timer_event is True


def test_forced_has_no_timer(simulator):
    """Entering Forced does NOT generate an automatic timer event."""
    simulator.process_reading(14.0)
    assert simulator.fsm.current_state == "Normal"

    # Jump straight to 18.5m
    res = simulator.process_reading(18.5)
    # res should contain only 1 event (no auto T)
    assert len(res) == 1
    assert simulator.fsm.current_state == "Forced"
    assert simulator.fsm.current_output == "FORCED"


def test_current_and_previous_reading_tracking(simulator):
    """Verify that current_reading and previous_reading are distinct across steps."""
    simulator.process_reading(14.2)
    assert simulator.current_reading == pytest.approx(14.2)
    assert simulator.previous_reading is None

    simulator.process_reading(14.6)
    assert simulator.current_reading == pytest.approx(14.6)
    assert simulator.previous_reading == pytest.approx(14.2)

    simulator.process_reading(15.0)
    assert simulator.current_reading == pytest.approx(15.0)
    assert simulator.previous_reading == pytest.approx(14.6)
    assert simulator.fsm.step_count == 3


def test_all_preset_scenarios_reach_expected_state(simulator, config):
    """Every preset scenario defined in scenarios.json must complete and reach expected final state."""
    for scen in config.scenarios:
        simulator.reset()
        simulator.run_scenario(scen.readings)
        assert simulator.fsm.current_state == scen.expected_final_state, (
            f"Scenario '{scen.name}' ended in {simulator.fsm.current_state}, "
            f"expected {scen.expected_final_state}"
        )

