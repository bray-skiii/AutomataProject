"""
Flood Early Warning Station simulation engine.
Coordinates reading processing, discrete symbol generation, Moore machine execution,
automatic timer T dispatch, device snapshot updates, and step logging.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple
from flood_fsm.application.devices import DeviceController, DeviceSnapshot, SMSMessage
from flood_fsm.application.fsm import MooreMachine, TransitionResult
from flood_fsm.application.symbols import SymbolClassification, SymbolGenerator
from flood_fsm.data.loader import SystemConfig


@dataclass(frozen=True)
class LogEntry:
    step: int
    time_str: str
    reading: Optional[float]
    rate: Optional[float]
    symbol: str
    symbol_char: str
    from_state: str
    to_state: str
    output: str
    sms_summary: str
    is_timer_event: bool
    is_injected: bool


class FloodSimulator:
    """
    Application-layer simulator managing the entire simulation lifecycle.
    Pure Python, no UI dependencies.
    """

    def __init__(self, config: SystemConfig):
        self.config = config
        self.symbol_gen = SymbolGenerator(config.thresholds)
        self.fsm = MooreMachine(config.machine, config.thresholds.symbol_to_character)
        self.device_ctrl = DeviceController(config.devices)

        # State tracking
        self.current_reading: Optional[float] = None
        self.previous_reading: Optional[float] = None
        self._last_reading: Optional[float] = None
        self.current_rate: Optional[float] = None
        self.reading_count = 0  # number of reading steps
        self.simulated_minutes = 0.0  # current time in minutes
        self.pending_timer_event: bool = False

        # Logs and snapshots
        self.log_history: List[LogEntry] = []
        self.current_snapshot: DeviceSnapshot = self.device_ctrl.compute_initial_snapshot(
            self.fsm.current_state, self.fsm.current_output
        )

        # Callbacks (for UI observation)
        self._on_step_callbacks: List[Callable[[LogEntry, DeviceSnapshot], None]] = []

    def register_step_callback(self, cb: Callable[[LogEntry, DeviceSnapshot], None]) -> None:
        """Register a listener invoked on each completed step."""
        self._on_step_callbacks.append(cb)

    def _notify_step(self, entry: LogEntry) -> None:
        for cb in self._on_step_callbacks:
            try:
                cb(entry, self.current_snapshot)
            except Exception:
                pass

    def _format_time(self, minutes_float: float) -> str:
        total_seconds = int(round(minutes_float * 60))
        mins = total_seconds // 60
        secs = total_seconds % 60
        return f"{mins:02d}:{secs:02d}"

    def reset(self) -> None:
        """Reset simulator to initial state at time 00:00."""
        self.fsm.reset()
        self.current_reading = None
        self.previous_reading = None
        self._last_reading = None
        self.current_rate = None
        self.reading_count = 0
        self.simulated_minutes = 0.0
        self.pending_timer_event = False
        self.log_history.clear()
        self.current_snapshot = self.device_ctrl.compute_initial_snapshot(
            self.fsm.current_state, self.fsm.current_output
        )

    def process_reading(self, reading: float, defer_timer: bool = False) -> List[Tuple[LogEntry, DeviceSnapshot]]:
        """
        Process a 1-minute water level reading:
        1. Validates level
        2. Advances simulated time by 1 sample interval
        3. Generates discrete symbol
        4. Steps FSM
        5. Checks for automatic T event (if entering Evac or Surge)
        Returns list of (LogEntry, DeviceSnapshot) produced during this reading step.
        """
        results: List[Tuple[LogEntry, DeviceSnapshot]] = []

        validated_level = self.symbol_gen.validate_reading(reading)
        self.reading_count += 1
        self.simulated_minutes = float(self.reading_count * self.config.thresholds.sample_interval_minutes)
        time_str = self._format_time(self.simulated_minutes)

        # Classify symbol
        classification = self.symbol_gen.classify_reading(validated_level, self._last_reading)
        prev_output = self.fsm.current_output
        from_state = self.fsm.current_state

        # Step FSM
        fsm_res = self.fsm.step(classification.symbol)
        
        # Update readings for this step
        self.previous_reading = self._last_reading
        self.current_reading = validated_level
        self.current_rate = classification.rate
        self._last_reading = validated_level

        # Compute device snapshot
        self.current_snapshot = self.device_ctrl.compute_snapshot(
            current_state=fsm_res.to_state,
            current_output=fsm_res.output,
            previous_output=prev_output,
            current_level=self.current_reading,
            current_rate=self.current_rate,
            simulated_time_str=time_str,
            is_reading_event=True,
        )

        # Build SMS summary
        if self.current_snapshot.dispatched_sms:
            sms_summary = "; ".join(
                f"[{m.recipient_label}] {m.text}" for m in self.current_snapshot.dispatched_sms
            )
        elif self.current_snapshot.sms_suppressed_note:
            sms_summary = self.current_snapshot.sms_suppressed_note
        else:
            sms_summary = "(none)"

        entry = LogEntry(
            step=self.fsm.step_count,
            time_str=time_str,
            reading=validated_level,
            rate=classification.rate,
            symbol=classification.symbol,
            symbol_char=classification.character,
            from_state=from_state,
            to_state=fsm_res.to_state,
            output=fsm_res.output,
            sms_summary=sms_summary,
            is_timer_event=False,
            is_injected=False,
        )
        self.log_history.append(entry)
        self._notify_step(entry)
        results.append((entry, self.current_snapshot))

        # Check for automatic Timer T event
        # Triggered when ENTERING Evac or Surge
        entered_timer_state = (
            fsm_res.to_state in self.config.thresholds.timer_eligible_states
            and from_state != fsm_res.to_state
        )

        if entered_timer_state:
            if not defer_timer:
                t_res = self._execute_timer_event()
                results.append(t_res)
            else:
                self.pending_timer_event = True

        return results

    def execute_pending_timer_event(self) -> Optional[Tuple[LogEntry, DeviceSnapshot]]:
        """Trigger the pending automatic T event (called when timer duration completes)."""
        if self.pending_timer_event:
            self.pending_timer_event = False
            return self._execute_timer_event()
        return None

    def _execute_timer_event(self) -> Tuple[LogEntry, DeviceSnapshot]:
        """Execute the automatic 30s timer expiration symbol T."""
        t_time_minutes = self.simulated_minutes + (self.config.thresholds.timer_delay_seconds / 60.0)
        t_time_str = self._format_time(t_time_minutes)

        t_class = self.symbol_gen.get_timer_symbol()
        prev_output = self.fsm.current_output
        from_state = self.fsm.current_state

        fsm_res = self.fsm.step(t_class.symbol)

        # T event has no reading, so current/previous readings remain intact
        self.current_snapshot = self.device_ctrl.compute_snapshot(
            current_state=fsm_res.to_state,
            current_output=fsm_res.output,
            previous_output=prev_output,
            current_level=self.current_reading,
            current_rate=self.current_rate,
            simulated_time_str=t_time_str,
            is_reading_event=False,
        )

        if self.current_snapshot.dispatched_sms:
            sms_summary = "; ".join(
                f"[{m.recipient_label}] {m.text}" for m in self.current_snapshot.dispatched_sms
            )
        elif self.current_snapshot.sms_suppressed_note:
            sms_summary = self.current_snapshot.sms_suppressed_note
        else:
            sms_summary = "(none)"

        entry = LogEntry(
            step=self.fsm.step_count,
            time_str=t_time_str,
            reading=None,
            rate=None,
            symbol=t_class.symbol,
            symbol_char=t_class.character,
            from_state=from_state,
            to_state=fsm_res.to_state,
            output=fsm_res.output,
            sms_summary=sms_summary,
            is_timer_event=True,
            is_injected=False,
        )
        self.log_history.append(entry)
        self._notify_step(entry)
        return (entry, self.current_snapshot)

    def inject_symbol(self, symbol_or_char: str, defer_timer: bool = False) -> List[Tuple[LogEntry, DeviceSnapshot]]:
        """
        Directly inject an input symbol (e.g. from dropdown a, b, c, d, r, s, t).
        Passes through the standard FSM and device pipeline using last known level.
        """
        results: List[Tuple[LogEntry, DeviceSnapshot]] = []
        classification = self.symbol_gen.symbol_for_injected_char(symbol_or_char)
        
        # Advance simulated time slightly for injection display if desired
        time_str = self._format_time(self.simulated_minutes)
        prev_output = self.fsm.current_output
        from_state = self.fsm.current_state

        fsm_res = self.fsm.step(classification.symbol)

        self.current_snapshot = self.device_ctrl.compute_snapshot(
            current_state=fsm_res.to_state,
            current_output=fsm_res.output,
            previous_output=prev_output,
            current_level=self.current_reading,
            current_rate=self.current_rate,
            simulated_time_str=time_str,
            is_reading_event=False,
        )

        if self.current_snapshot.dispatched_sms:
            sms_summary = "; ".join(
                f"[{m.recipient_label}] {m.text}" for m in self.current_snapshot.dispatched_sms
            )
        elif self.current_snapshot.sms_suppressed_note:
            sms_summary = self.current_snapshot.sms_suppressed_note
        else:
            sms_summary = "(none)"

        entry = LogEntry(
            step=self.fsm.step_count,
            time_str=time_str,
            reading=self.current_reading,
            rate=self.current_rate,
            symbol=classification.symbol,
            symbol_char=classification.character,
            from_state=from_state,
            to_state=fsm_res.to_state,
            output=fsm_res.output,
            sms_summary=sms_summary,
            is_timer_event=(classification.symbol == "T"),
            is_injected=True,
        )
        self.log_history.append(entry)
        self._notify_step(entry)
        results.append((entry, self.current_snapshot))

        # If injected symbol caused entry to Evac or Surge, generate auto T
        if (
            fsm_res.to_state in self.config.thresholds.timer_eligible_states
            and from_state != fsm_res.to_state
            and classification.symbol != "T"
        ):
            if not defer_timer:
                t_res = self._execute_timer_event()
                results.append(t_res)
            else:
                self.pending_timer_event = True

        return results

    def run_scenario(self, readings: List[float]) -> List[Tuple[LogEntry, DeviceSnapshot]]:
        """Run a full scenario sequence of readings."""
        all_results: List[Tuple[LogEntry, DeviceSnapshot]] = []
        for r in readings:
            res = self.process_reading(r)
            all_results.extend(res)
        return all_results

