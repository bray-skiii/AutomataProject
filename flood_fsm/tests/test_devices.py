"""
Unit tests for simulated hardware device drivers and pure-data DeviceSnapshot computation.
"""

import pytest
from flood_fsm.application.devices import DeviceController
from flood_fsm.data.loader import load_all_configs


@pytest.fixture
def config():
    return load_all_configs()


@pytest.fixture
def dev_ctrl(config):
    return DeviceController(config.devices)


def test_initial_device_snapshot(dev_ctrl):
    """Initial state: Normal/MONITOR, display and logger active, siren/beacon/voice off, no SMS."""
    snap = dev_ctrl.compute_initial_snapshot("Normal", "MONITOR")
    assert snap.state == "Normal"
    assert snap.output_code == "MONITOR"
    assert "display" in snap.active_devices
    assert "logger" in snap.active_devices
    assert "siren" not in snap.active_devices
    assert snap.siren_active is False
    assert snap.beacon_mode == "OFF"
    assert snap.voice_active is False
    assert len(snap.dispatched_sms) == 0


def test_device_active_configurations(dev_ctrl):
    """Test active devices and physical states for each output code."""
    # 1. MONITOR
    snap_mon = dev_ctrl.compute_snapshot(
        "Normal", "MONITOR", "MONITOR", 14.2, -0.2, "01:00", is_reading_event=True
    )
    assert snap_mon.beacon_mode == "OFF"
    assert snap_mon.siren_active is False
    assert snap_mon.voice_active is False

    # 2. ADVISE
    snap_adv = dev_ctrl.compute_snapshot(
        "Prep", "ADVISE", "MONITOR", 15.0, 0.4, "02:00", is_reading_event=True
    )
    assert snap_adv.beacon_mode == "slow"
    assert snap_adv.siren_active is False
    assert snap_adv.voice_active is False
    # ADVISE sends ONLY sms_team
    assert len(snap_adv.dispatched_sms) == 1
    assert snap_adv.dispatched_sms[0].channel == "sms_team"
    assert "15.0 m" in snap_adv.dispatched_sms[0].text

    # 3. SURGE
    snap_surge = dev_ctrl.compute_snapshot(
        "Surge", "SURGE", "ADVISE", 15.6, 0.6, "03:00", is_reading_event=True
    )
    assert snap_surge.beacon_mode == "fast"
    assert snap_surge.siren_active is True
    assert snap_surge.voice_active is True
    assert snap_surge.voice_announcement_key == "rapid_rise"
    assert len(snap_surge.dispatched_sms) == 2
    team_msg = [m for m in snap_surge.dispatched_sms if m.channel == "sms_team"][0]
    pub_msg = [m for m in snap_surge.dispatched_sms if m.channel == "sms_public"][0]
    assert "+0.6" in team_msg.text
    assert "rising rapidly" in pub_msg.text

    # 4. ALARM (Evac)
    snap_alarm = dev_ctrl.compute_snapshot(
        "Evac", "ALARM", "ADVISE", 16.5, 0.4, "04:00", is_reading_event=True
    )
    assert snap_alarm.beacon_mode == "fast"
    assert snap_alarm.siren_active is True
    assert snap_alarm.voice_active is True
    assert snap_alarm.voice_announcement_key == "evacuation"

    # 5. SILENT
    snap_silent = dev_ctrl.compute_snapshot(
        "Silenced", "SILENT", "SURGE", 15.6, 0.0, "04:30", is_reading_event=False
    )
    assert snap_silent.beacon_mode == "fast"
    assert snap_silent.siren_active is False
    assert snap_silent.voice_active is False
    assert len(snap_silent.dispatched_sms) == 2
    assert any("silenced" in m.text.lower() for m in snap_silent.dispatched_sms)

    # 6. FORCED
    snap_forced = dev_ctrl.compute_snapshot(
        "Forced", "FORCED", "SILENT", 18.2, 0.5, "05:00", is_reading_event=True
    )
    assert snap_forced.beacon_mode == "fast"
    assert snap_forced.siren_active is True
    assert snap_forced.voice_active is True
    assert "≥" in snap_forced.display_text  # Real unicode ≥ symbol

    # 7. HOLD
    snap_hold = dev_ctrl.compute_snapshot(
        "Recovery", "HOLD", "SILENT", 15.5, -0.4, "06:00", is_reading_event=True
    )
    assert snap_hold.beacon_mode == "slow"
    assert snap_hold.siren_active is False
    assert snap_hold.voice_active is False
    # HOLD sends ONLY sms_public
    assert len(snap_hold.dispatched_sms) == 1
    assert snap_hold.dispatched_sms[0].channel == "sms_public"


def test_sms_suppression_when_output_unchanged(dev_ctrl):
    """
    Device driver sends SMS ONLY when lambda changes.
    Prep -> PrepClear keeps ADVISE (no new SMS).
    Recovery -> Clearing keeps HOLD (no new SMS).
    """
    # Prep -> PrepClear (ADVISE -> ADVISE)
    snap_prep_clear = dev_ctrl.compute_snapshot(
        current_state="PrepClear",
        current_output="ADVISE",
        previous_output="ADVISE",
        current_level=14.7,
        current_rate=-0.5,
        simulated_time_str="03:00",
        is_reading_event=True,
    )
    assert len(snap_prep_clear.dispatched_sms) == 0
    assert snap_prep_clear.sms_suppressed_note == "no new SMS (output unchanged)"

    # Recovery -> Clearing (HOLD -> HOLD)
    snap_clearing = dev_ctrl.compute_snapshot(
        current_state="Clearing",
        current_output="HOLD",
        previous_output="HOLD",
        current_level=14.8,
        current_rate=-0.7,
        simulated_time_str="07:00",
        is_reading_event=True,
    )
    assert len(snap_clearing.dispatched_sms) == 0
    assert snap_clearing.sms_suppressed_note == "no new SMS (output unchanged)"


def test_timing_constants():
    """Verify siren and announcement duration constants are defined and positive."""
    from flood_fsm.presentation.constants import ANNOUNCE_DURATION_MS, SIREN_DURATION_MS
    assert isinstance(SIREN_DURATION_MS, int) and SIREN_DURATION_MS > 0
    assert isinstance(ANNOUNCE_DURATION_MS, int) and ANNOUNCE_DURATION_MS > 0


def test_deferred_timer_holding(config):
    """Verify that defer_timer=True holds state in Surge/Evac until triggered."""
    from flood_fsm.application.simulator import FloodSimulator
    sim = FloodSimulator(config)
    sim.process_reading(14.2)
    assert sim.fsm.current_state == "Normal"

    # Step to Surge with defer_timer=True
    sim.process_reading(15.6, defer_timer=True)
    # Must remain in Surge with pending timer event
    assert sim.fsm.current_state == "Surge"
    assert sim.fsm.current_output == "SURGE"
    assert sim.pending_timer_event is True
    assert sim.current_snapshot.siren_active is True
    assert sim.current_snapshot.voice_active is True

    # Now simulate timer expiration callback
    t_res = sim.execute_pending_timer_event()
    assert t_res is not None
    assert sim.fsm.current_state == "Silenced"
    assert sim.fsm.current_output == "SILENT"
    assert sim.pending_timer_event is False
    assert sim.current_snapshot.siren_active is False
    assert sim.current_snapshot.voice_active is False

