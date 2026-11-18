"""
Data layer loader and validator for the Flood Early Warning Station Moore Machine.
Loads thresholds, machine specification, device settings, and scenario presets from JSON.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class DataValidationError(Exception):
    """Raised when JSON configuration fails semantic or structural validation."""
    pass


@dataclass(frozen=True)
class ThresholdsConfig:
    prep: float
    critical: float
    forced: float
    rapid_rise_min: float
    min_level: float
    max_level: float
    sample_interval_minutes: float
    timer_delay_seconds: float
    timer_eligible_states: List[str]
    first_reading_rule: Dict[str, Any]
    symbol_to_character: Dict[str, str]
    character_to_symbol: Dict[str, str]


@dataclass(frozen=True)
class MachineConfig:
    name: str
    states: List[str]
    alphabet: List[str]
    start_state: str
    outputs: List[str]
    state_outputs: Dict[str, str]
    state_colors: Dict[str, str]
    transitions: Dict[str, Dict[str, str]]


@dataclass(frozen=True)
class OutputDeviceConfig:
    active_devices: List[str]
    display_text: str
    beacon: str
    siren: str
    voice: str
    sms_team: Optional[str]
    sms_public: Optional[str]


@dataclass(frozen=True)
class DevicesConfig:
    device_descriptions: Dict[str, str]
    voice_scripts: Dict[str, str]
    output_configurations: Dict[str, OutputDeviceConfig]


@dataclass(frozen=True)
class Scenario:
    id: str
    name: str
    description: str
    readings: List[float]
    expected_final_state: str


@dataclass(frozen=True)
class SystemConfig:
    thresholds: ThresholdsConfig
    machine: MachineConfig
    devices: DevicesConfig
    scenarios: List[Scenario]


def get_default_data_dir() -> Path:
    """Return the absolute path to the directory containing JSON data files."""
    return Path(__file__).resolve().parent


def load_json_file(file_path: Path) -> Dict[str, Any]:
    """Safely read and parse a JSON file."""
    if not file_path.exists():
        raise DataValidationError(f"Required configuration file not found: {file_path}")
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"Invalid JSON syntax in {file_path.name}: {exc}") from exc
    except Exception as exc:
        raise DataValidationError(f"Error reading {file_path.name}: {exc}") from exc


def validate_machine_totality_and_determinism(
    states: List[str],
    alphabet: List[str],
    transitions: Dict[str, Dict[str, str]],
    outputs: List[str],
    state_outputs: Dict[str, str],
    start_state: str,
) -> Tuple[bool, List[str]]:
    """
    Validate that the Moore machine is total and deterministic:
    - Every state x symbol pair is explicitly defined.
    - Exactly one destination state exists per pair.
    - Start state exists in Q.
    - Every state maps to a valid output in Delta.
    """
    errors: List[str] = []
    state_set = set(states)
    alphabet_set = set(alphabet)
    output_set = set(outputs)

    if start_state not in state_set:
        errors.append(f"Start state '{start_state}' is not in states list {states}")

    # Check state outputs
    for s in states:
        if s not in state_outputs:
            errors.append(f"State '{s}' has no output assigned in state_outputs")
        elif state_outputs[s] not in output_set:
            errors.append(
                f"State '{s}' output '{state_outputs[s]}' is not in defined outputs {outputs}"
            )

    # Check transitions
    for s in states:
        if s not in transitions:
            errors.append(f"Missing transition row for state '{s}'")
            continue
        row = transitions[s]
        for sym in alphabet:
            if sym not in row:
                errors.append(f"Missing transition (non-total) for pair: ({s}, {sym})")
            else:
                dest = row[sym]
                if not isinstance(dest, str) or not dest:
                    errors.append(f"Invalid or empty target for pair ({s}, {sym}): '{dest}'")
                elif dest not in state_set:
                    errors.append(f"Target state '{dest}' for pair ({s}, {sym}) not in states list")

    return (len(errors) == 0, errors)


def load_all_configs(data_dir: Optional[Path] = None) -> SystemConfig:
    """
    Load and validate all four configuration files:
    thresholds.json, machine.json, devices.json, scenarios.json.
    """
    if data_dir is None:
        data_dir = get_default_data_dir()

    # 1. Load thresholds
    thresh_raw = load_json_file(data_dir / "thresholds.json")
    try:
        thresholds = ThresholdsConfig(
            prep=float(thresh_raw["level_thresholds"]["prep"]),
            critical=float(thresh_raw["level_thresholds"]["critical"]),
            forced=float(thresh_raw["level_thresholds"]["forced"]),
            rapid_rise_min=float(thresh_raw["rate_thresholds"]["rapid_rise_min"]),
            min_level=float(thresh_raw["input_limits"]["min_level"]),
            max_level=float(thresh_raw["input_limits"]["max_level"]),
            sample_interval_minutes=float(thresh_raw["time_settings"]["sample_interval_minutes"]),
            timer_delay_seconds=float(thresh_raw["time_settings"]["timer_delay_seconds"]),
            timer_eligible_states=list(thresh_raw["timer_eligible_states"]),
            first_reading_rule=dict(thresh_raw["first_reading_rule"]),
            symbol_to_character=dict(thresh_raw["symbol_to_character"]),
            character_to_symbol=dict(thresh_raw["character_to_symbol"]),
        )
    except KeyError as exc:
        raise DataValidationError(f"Missing expected key in thresholds.json: {exc}") from exc

    # 2. Load machine
    mach_raw = load_json_file(data_dir / "machine.json")
    try:
        states = list(mach_raw["states"])
        alphabet = list(mach_raw["alphabet"])
        start_state = str(mach_raw["start_state"])
        outputs = list(mach_raw["outputs"])
        state_outputs = dict(mach_raw["state_outputs"])
        state_colors = dict(mach_raw["state_colors"])
        transitions = {k: dict(v) for k, v in mach_raw["transitions"].items()}

        is_valid, validation_errors = validate_machine_totality_and_determinism(
            states=states,
            alphabet=alphabet,
            transitions=transitions,
            outputs=outputs,
            state_outputs=state_outputs,
            start_state=start_state,
        )
        if not is_valid:
            error_msg = "Machine validation failed:\n" + "\n".join(f" - {e}" for e in validation_errors)
            raise DataValidationError(error_msg)

        machine = MachineConfig(
            name=str(mach_raw.get("name", "Moore Machine")),
            states=states,
            alphabet=alphabet,
            start_state=start_state,
            outputs=outputs,
            state_outputs=state_outputs,
            state_colors=state_colors,
            transitions=transitions,
        )
    except KeyError as exc:
        raise DataValidationError(f"Missing expected key in machine.json: {exc}") from exc

    # 3. Load devices
    dev_raw = load_json_file(data_dir / "devices.json")
    try:
        output_configs: Dict[str, OutputDeviceConfig] = {}
        for out_name, out_data in dev_raw["output_configurations"].items():
            output_configs[out_name] = OutputDeviceConfig(
                active_devices=list(out_data["active_devices"]),
                display_text=str(out_data["display_text"]),
                beacon=str(out_data["beacon"]),
                siren=str(out_data["siren"]),
                voice=str(out_data["voice"]),
                sms_team=out_data.get("sms_team"),
                sms_public=out_data.get("sms_public"),
            )
        devices = DevicesConfig(
            device_descriptions=dict(dev_raw["device_descriptions"]),
            voice_scripts=dict(dev_raw["voice_scripts"]),
            output_configurations=output_configs,
        )
    except KeyError as exc:
        raise DataValidationError(f"Missing expected key in devices.json: {exc}") from exc

    # 4. Load scenarios
    scen_raw = load_json_file(data_dir / "scenarios.json")
    try:
        scenarios: List[Scenario] = []
        for s in scen_raw["scenarios"]:
            scenarios.append(
                Scenario(
                    id=str(s["id"]),
                    name=str(s["name"]),
                    description=str(s["description"]),
                    readings=[float(r) for r in s["readings"]],
                    expected_final_state=str(s["expected_final_state"]),
                )
            )
    except KeyError as exc:
        raise DataValidationError(f"Missing expected key in scenarios.json: {exc}") from exc

    return SystemConfig(
        thresholds=thresholds,
        machine=machine,
        devices=devices,
        scenarios=scenarios,
    )

