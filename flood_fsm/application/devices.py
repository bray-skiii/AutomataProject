"""
Simulated hardware device driver logic and pure-data DeviceSnapshot computation.
Controls display, logger, beacon, siren, voice, and GSM SMS dispatchers.
Pure Python - fully testable without PySide6.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from flood_fsm.data.loader import DevicesConfig, OutputDeviceConfig


@dataclass(frozen=True)
class SMSMessage:
    channel: str       # 'sms_team' or 'sms_public'
    recipient_label: str  # 'Responders' or 'Affected public'
    timestamp: str     # 'mm:ss'
    text: str


@dataclass(frozen=True)
class DeviceSnapshot:
    state: str
    output_code: str
    active_devices: List[str]
    display_text: str
    logger_record: Optional[str]
    beacon_mode: str          # 'OFF', 'slow', 'fast'
    siren_active: bool
    voice_active: bool
    voice_announcement_key: Optional[str]
    voice_caption: Optional[str]
    dispatched_sms: List[SMSMessage]
    sms_suppressed_note: Optional[str]


class DeviceController:
    """
    Computes pure-data DeviceSnapshot based on Moore machine output lambda(q).
    Enforces device rules including SMS dispatch on lambda change only.
    """

    def __init__(self, config: DevicesConfig):
        self.config = config

    def _format_template(self, template: Optional[str], level: Optional[float], rate: Optional[float]) -> Optional[str]:
        if not template:
            return None
        
        h_str = f"{level:.1f}" if level is not None else "--.-"
        if rate is not None:
            r_str = f"{rate:+.1f}"
        else:
            r_str = "+0.0"
        
        return template.replace("{h}", h_str).replace("{r}", r_str)

    def compute_initial_snapshot(self, initial_state: str, initial_output: str) -> DeviceSnapshot:
        """
        Initial state before any reading (Normal / MONITOR).
        Display and logger active; beacon, siren, voice off; no SMS.
        """
        out_cfg = self.config.output_configurations.get(
            initial_output,
            OutputDeviceConfig(
                active_devices=["display", "logger"],
                display_text="NORMAL: MONITORING",
                beacon="OFF",
                siren="OFF",
                voice="OFF",
                sms_team=None,
                sms_public=None,
            ),
        )
        display_full = f"{out_cfg.display_text}  |  --.- m"

        return DeviceSnapshot(
            state=initial_state,
            output_code=initial_output,
            active_devices=list(out_cfg.active_devices),
            display_text=display_full,
            logger_record="[00:00] INIT: Station online. State: Normal, Output: MONITOR",
            beacon_mode="OFF",
            siren_active=False,
            voice_active=False,
            voice_announcement_key=None,
            voice_caption=None,
            dispatched_sms=[],
            sms_suppressed_note=None,
        )

    def compute_snapshot(
        self,
        current_state: str,
        current_output: str,
        previous_output: Optional[str],
        current_level: Optional[float],
        current_rate: Optional[float],
        simulated_time_str: str,
        is_reading_event: bool,
    ) -> DeviceSnapshot:
        """
        Compute the hardware device states following an FSM transition.
        """
        out_cfg = self.config.output_configurations.get(current_output)
        if not out_cfg:
            raise KeyError(f"No configuration found in devices.json for output '{current_output}'")

        # 1. Display text
        level_str = f"{current_level:.1f} m" if current_level is not None else "--.- m"
        display_text = f"{out_cfg.display_text}  |  {level_str}"

        # 2. Logger record (only for readings, not for T timer events)
        logger_record: Optional[str] = None
        if is_reading_event and current_level is not None:
            rate_part = f" (rate: {current_rate:+.1f} m/min)" if current_rate is not None else ""
            logger_record = (
                f"[{simulated_time_str}] LEVEL: {current_level:.1f}m{rate_part} -> "
                f"STATE: {current_state} (OUTPUT: {current_output})"
            )

        # 3. Beacon mode
        raw_beacon = out_cfg.beacon.upper()
        if "FAST" in raw_beacon:
            beacon_mode = "fast"
        elif "SLOW" in raw_beacon:
            beacon_mode = "slow"
        else:
            beacon_mode = "OFF"

        # 4. Siren
        siren_active = ("ON" in out_cfg.siren.upper())

        # 5. Voice
        voice_raw = out_cfg.voice
        voice_active = voice_raw != "OFF"
        voice_announcement_key = voice_raw if voice_active else None
        voice_caption = self.config.voice_scripts.get(voice_raw) if voice_active else None

        # 6. SMS Dispatch (ONLY WHEN lambda changes)
        output_changed = (previous_output is not None and previous_output != current_output)
        dispatched_sms: List[SMSMessage] = []
        sms_suppressed_note: Optional[str] = None

        if previous_output is None:
            # Step 0 / initial state: no SMS sent
            sms_suppressed_note = None
        elif output_changed:
            # Output changed: dispatch any active messages configured for the new output
            if out_cfg.sms_team:
                msg_text = self._format_template(out_cfg.sms_team, current_level, current_rate)
                if msg_text:
                    dispatched_sms.append(
                        SMSMessage(
                            channel="sms_team",
                            recipient_label="Responders",
                            timestamp=simulated_time_str,
                            text=msg_text,
                        )
                    )
            if out_cfg.sms_public:
                msg_text = self._format_template(out_cfg.sms_public, current_level, current_rate)
                if msg_text:
                    dispatched_sms.append(
                        SMSMessage(
                            channel="sms_public",
                            recipient_label="Affected public",
                            timestamp=simulated_time_str,
                            text=msg_text,
                        )
                    )
        else:
            # Output unchanged
            sms_suppressed_note = "no new SMS (output unchanged)"

        return DeviceSnapshot(
            state=current_state,
            output_code=current_output,
            active_devices=list(out_cfg.active_devices),
            display_text=display_text,
            logger_record=logger_record,
            beacon_mode=beacon_mode,
            siren_active=siren_active,
            voice_active=voice_active,
            voice_announcement_key=voice_announcement_key,
            voice_caption=voice_caption,
            dispatched_sms=dispatched_sms,
            sms_suppressed_note=sms_suppressed_note,
        )

