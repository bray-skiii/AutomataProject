"""
Simulated hardware device widgets for the Flood Early Warning Station dashboard.
Visually renders all 7 devices: LCD display, memory card logger, flashing beacon lamp,
animated siren, looped voice announcement speaker with captions, and GSM SMS phone panels.
Pure presentation: renders pure-data DeviceSnapshots reported by the Application layer.
"""

from __future__ import annotations

import math
from typing import List, Optional

from PySide6.QtCore import QPointF, QRectF, QTime, QTimer, Qt
from PySide6.QtGui import QPolygonF, QBrush, QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from flood_fsm.application.devices import DeviceSnapshot, SMSMessage


class LCDDisplayWidget(QFrame):
    """Simulated LCD/LED hardware panel showing state label and water level."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("lcdFrame")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet("""
            QFrame#lcdFrame {
                background-color: #030712;
                border: 2px solid #374151;
                border-radius: 8px;
                padding: 8px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)

        # Header tag
        hdr_layout = QHBoxLayout()
        hdr_label = QLabel("SYSTEM STATUS LCD DISPLAY")
        hdr_label.setStyleSheet("color: #6b7280; font-size: 10px; font-weight: bold; letter-spacing: 1px;")
        self.status_led = QLabel("● ACTIVE")
        self.status_led.setStyleSheet("color: #10b981; font-size: 10px; font-weight: bold;")
        hdr_layout.addWidget(hdr_label)
        hdr_layout.addStretch()
        hdr_layout.addWidget(self.status_led)
        layout.addLayout(hdr_layout)

        # Main LCD text
        self.text_label = QLabel("NORMAL: MONITORING  |  --.- m")
        self.text_label.setStyleSheet("""
            color: #38bdf8;
            font-family: 'Consolas', 'Courier New', monospace;
            font-size: 16px;
            font-weight: bold;
            padding: 6px 0;
        """)
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.text_label)

    def update_snapshot(self, snapshot: DeviceSnapshot) -> None:
        self.text_label.setText(snapshot.display_text)
        # Color LCD text according to state severity
        if snapshot.output_code in ("SURGE", "ALARM", "FORCED"):
            self.text_label.setStyleSheet("""
                color: #ef4444;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 16px;
                font-weight: bold;
                padding: 6px 0;
            """)
        elif snapshot.output_code == "ADVISE":
            self.text_label.setStyleSheet("""
                color: #f59e0b;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 16px;
                font-weight: bold;
                padding: 6px 0;
            """)
        elif snapshot.output_code in ("SILENT", "HOLD"):
            self.text_label.setStyleSheet("""
                color: #34d399;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 16px;
                font-weight: bold;
                padding: 6px 0;
            """)
        else:
            self.text_label.setStyleSheet("""
                color: #38bdf8;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 16px;
                font-weight: bold;
                padding: 6px 0;
            """)


class LoggerMemoryCardWidget(QFrame):
    """Simulated hardware memory card logging state transitions and samples."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("loggerCard")
        self.setStyleSheet("""
            QFrame#loggerCard {
                background-color: #0b0f19;
                border: 1px solid #1f2937;
                border-radius: 8px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)

        # Card header
        hdr = QHBoxLayout()
        title = QLabel("MEMORY CARD LOG [SDHC 32GB]")
        title.setStyleSheet("color: #9ca3af; font-size: 11px; font-weight: bold;")
        self.rec_light = QLabel("● REC")
        self.rec_light.setStyleSheet("color: #ef4444; font-size: 10px; font-weight: bold;")
        hdr.addWidget(title)
        hdr.addStretch()
        hdr.addWidget(self.rec_light)
        layout.addLayout(hdr)

        self.log_text = QPlainTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(110)
        self.log_text.setStyleSheet("""
            QPlainTextEdit {
                background-color: #030712;
                color: #4ade80;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
                border: 1px solid #1e293b;
                border-radius: 4px;
            }
        """)
        layout.addWidget(self.log_text)

    def append_record(self, record_line: str) -> None:
        self.log_text.appendPlainText(record_line)
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    def clear(self) -> None:
        self.log_text.clear()


class BeaconLampWidget(QWidget):
    """Animated circular warning light flashing slow (~1.5s) or fast (~0.25s)."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimumSize(80, 80)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.beacon_mode: str = "OFF"  # 'OFF', 'slow', 'fast'
        self.is_lit: bool = False
        self.elapsed_ms: int = 0

        # Dedicated animation timer (runs at 50ms ticks, strictly for visual pulse)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(50)
        self._anim_timer.timeout.connect(self._on_anim_tick)
        self._anim_timer.start()

    def set_mode(self, mode: str) -> None:
        self.beacon_mode = mode
        if mode == "OFF":
            self.is_lit = False
        self.update()

    def _on_anim_tick(self) -> None:
        self.elapsed_ms += 50
        if self.beacon_mode == "OFF":
            self.is_lit = False
        elif self.beacon_mode == "slow":
            # ~1.5 s cycle (750ms ON, 750ms OFF)
            self.is_lit = (self.elapsed_ms % 1500) < 750
        elif self.beacon_mode == "fast":
            # ~0.25 s cycle (4 Hz: 125ms ON, 125ms OFF)
            self.is_lit = (self.elapsed_ms % 250) < 125
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        center = QPointF(w / 2.0, h / 2.0)
        radius = min(w, h) / 2.0 - 10.0

        # Base bezel
        painter.setBrush(QBrush(QColor("#1e293b")))
        painter.setPen(QPen(QColor("#475569"), 3))
        painter.drawEllipse(center, radius + 4, radius + 4)

        if self.is_lit:
            # Color: amber for slow flash, red for fast flash
            lamp_color = QColor("#f59e0b") if self.beacon_mode == "slow" else QColor("#ef4444")
            # Glowing outer aura
            glow_color = QColor(lamp_color)
            glow_color.setAlpha(90)
            painter.setBrush(QBrush(glow_color))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(center, radius + 8, radius + 8)

            # Core bright lamp
            painter.setBrush(QBrush(lamp_color))
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.drawEllipse(center, radius, radius)
        else:
            # Unlit dark lens
            painter.setBrush(QBrush(QColor("#334155")))
            painter.setPen(QPen(QColor("#1e293b"), 2))
            painter.drawEllipse(center, radius, radius)


class SirenWidget(QWidget):
    """Emergency siren horn with animated sound wave propagation when active."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimumSize(80, 80)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.is_active: bool = False
        self.wave_phase: float = 0.0

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(60)
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_timer.start()

    def set_active(self, active: bool) -> None:
        self.is_active = active
        self.update()

    def _on_tick(self) -> None:
        if self.is_active:
            self.wave_phase = (self.wave_phase + 0.15) % 1.0
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Draw Horn Speaker Base
        horn_color = QColor("#ef4444") if self.is_active else QColor("#64748b")
        painter.setBrush(QBrush(horn_color))
        painter.setPen(QPen(QColor("#000000"), 1.5))

        # Horn polygon
        horn = QPolygonF([
            QPointF(15, 30),
            QPointF(35, 20),
            QPointF(35, 60),
            QPointF(15, 50),
        ])
        painter.drawPolygon(horn)
        # Horn driver body
        painter.drawRect(8, 32, 10, 16)

        # Draw sound waves
        if self.is_active:
            wave_pen = QPen(QColor("#ef4444"), 2.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for i in range(3):
                phase_off = (self.wave_phase + i * 0.33) % 1.0
                r = 15.0 + phase_off * 28.0
                alpha = int(255 * (1.0 - phase_off))
                wave_pen.setColor(QColor(239, 68, 68, alpha))
                painter.setPen(wave_pen)
                painter.drawArc(QRectF(35 - r, 40 - r, r * 2, r * 2), -50 * 16, 100 * 16)
        else:
            dim_pen = QPen(QColor("#475569"), 1.5)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(dim_pen)
            painter.drawArc(QRectF(35 - 20, 40 - 20, 40, 40), -40 * 16, 80 * 16)


class VoiceSpeakerWidget(QFrame):
    """Speaker icon with looping recorded evacuation announcement caption."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("voiceFrame")
        self.setStyleSheet("""
            QFrame#voiceFrame {
                background-color: #0b0f19;
                border: 1px solid #1f2937;
                border-radius: 8px;
                padding: 6px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)

        top_row = QHBoxLayout()
        self.icon_label = QLabel("📢 SPEAKER: [OFF]")
        self.icon_label.setStyleSheet("color: #64748b; font-weight: bold; font-size: 11px;")
        top_row.addWidget(self.icon_label)
        top_row.addStretch()
        layout.addLayout(top_row)

        self.caption_label = QLabel("(No active voice broadcast)")
        self.caption_label.setWordWrap(True)
        self.caption_label.setStyleSheet("""
            color: #94a3b8;
            font-size: 11px;
            font-style: italic;
            padding: 4px;
            background-color: #030712;
            border-radius: 4px;
        """)
        layout.addWidget(self.caption_label)

    def update_voice(self, active: bool, announcement_key: Optional[str], caption: Optional[str]) -> None:
        if active and caption:
            self.icon_label.setText(f"📢 VOICE ANNOUNCEMENT [{announcement_key.upper()} - LOOPING]")
            self.icon_label.setStyleSheet("color: #ef4444; font-weight: bold; font-size: 11px;")
            self.caption_label.setText(f'"{caption}"')
            self.caption_label.setStyleSheet("""
                color: #fef08a;
                font-size: 11px;
                font-weight: 600;
                padding: 4px;
                background-color: #172554;
                border: 1px solid #1d4ed8;
                border-radius: 4px;
            """)
        else:
            self.icon_label.setText("📢 SPEAKER: [OFF]")
            self.icon_label.setStyleSheet("color: #64748b; font-weight: bold; font-size: 11px;")
            self.caption_label.setText("(No active voice broadcast)")
            self.caption_label.setStyleSheet("""
                color: #64748b;
                font-size: 11px;
                font-style: italic;
                padding: 4px;
                background-color: #030712;
                border-radius: 4px;
            """)


class SMSPhonePanel(QFrame):
    """Simulated GSM cellular terminal displaying SMS inbox with timestamps."""

    def __init__(self, title: str, channel: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.channel = channel
        self.setObjectName("smsPhone")
        self.setStyleSheet("""
            QFrame#smsPhone {
                background-color: #0b0f19;
                border: 1px solid #1f2937;
                border-radius: 8px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)

        hdr = QHBoxLayout()
        icon = QLabel("📱")
        lbl = QLabel(title.upper())
        lbl.setStyleSheet("color: #38bdf8; font-weight: bold; font-size: 11px;")
        self.count_badge = QLabel("0 msgs")
        self.count_badge.setStyleSheet("color: #94a3b8; font-size: 10px;")
        hdr.addWidget(icon)
        hdr.addWidget(lbl)
        hdr.addStretch()
        hdr.addWidget(self.count_badge)
        layout.addLayout(hdr)

        self.msg_list = QListWidget()
        self.msg_list.setStyleSheet("""
            QListWidget {
                background-color: #030712;
                border: 1px solid #1e293b;
                border-radius: 4px;
                color: #f8fafc;
                font-size: 11px;
            }
            QListWidget::item {
                padding: 4px;
                border-bottom: 1px solid #1e293b;
            }
        """)
        layout.addWidget(self.msg_list)
        self.msg_count = 0

    def add_message(self, msg: SMSMessage) -> None:
        self.msg_count += 1
        self.count_badge.setText(f"{self.msg_count} msgs")
        item_text = f"[{msg.timestamp}] {msg.text}"
        item = QListWidgetItem(item_text)
        item.setForeground(QColor("#38bdf8" if self.channel == "sms_team" else "#f97316"))
        self.msg_list.insertItem(0, item)  # Newest on top
        self.msg_list.setCurrentRow(0)

    def clear(self) -> None:
        self.msg_list.clear()
        self.msg_count = 0
        self.count_badge.setText("0 msgs")


class DeviceStationPanel(QFrame):
    """Unified Control Station holding all 7 simulated hardware devices."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("stationCard")

        self.lcd = LCDDisplayWidget()
        self.logger = LoggerMemoryCardWidget()
        self.beacon = BeaconLampWidget()
        self.siren = SirenWidget()
        self.voice = VoiceSpeakerWidget()
        self.sms_team = SMSPhonePanel("Responders GSM", "sms_team")
        self.sms_public = SMSPhonePanel("Affected Public GSM", "sms_public")

        self._init_layout()

    def _init_layout(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(10)

        # Title banner
        title = QLabel("HARDWARE DEVICE STATUS STATION")
        title.setStyleSheet("font-size: 12px; font-weight: bold; color: #cbd5e1; letter-spacing: 0.5px;")
        main_layout.addWidget(title)

        # Row 1: LCD Panel
        main_layout.addWidget(self.lcd)

        # Row 2: Physical Warning Devices (Beacon + Siren + Voice Speaker)
        warning_group = QFrame()
        warning_group.setStyleSheet("background-color: #0b0f19; border: 1px solid #1f2937; border-radius: 8px;")
        w_layout = QHBoxLayout(warning_group)
        w_layout.setContentsMargins(10, 8, 10, 8)

        # Beacon unit
        beacon_box = QVBoxLayout()
        beacon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b_label = QLabel("BEACON LAMP")
        b_label.setStyleSheet("font-size: 10px; font-weight: bold; color: #94a3b8;")
        self.beacon_status_lbl = QLabel("OFF")
        self.beacon_status_lbl.setStyleSheet("font-size: 9px; color: #64748b; font-weight: bold;")
        beacon_box.addWidget(b_label, alignment=Qt.AlignmentFlag.AlignCenter)
        beacon_box.addWidget(self.beacon, alignment=Qt.AlignmentFlag.AlignCenter)
        beacon_box.addWidget(self.beacon_status_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        w_layout.addLayout(beacon_box)

        # Siren unit
        siren_box = QVBoxLayout()
        siren_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s_label = QLabel("ALARM SIREN")
        s_label.setStyleSheet("font-size: 10px; font-weight: bold; color: #94a3b8;")
        self.siren_status_lbl = QLabel("OFF")
        self.siren_status_lbl.setStyleSheet("font-size: 9px; color: #64748b; font-weight: bold;")
        siren_box.addWidget(s_label, alignment=Qt.AlignmentFlag.AlignCenter)
        siren_box.addWidget(self.siren, alignment=Qt.AlignmentFlag.AlignCenter)
        siren_box.addWidget(self.siren_status_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        w_layout.addLayout(siren_box)

        # Voice Speaker unit
        w_layout.addWidget(self.voice, stretch=2)

        main_layout.addWidget(warning_group)

        # Row 3: Memory Card Logger
        main_layout.addWidget(self.logger)

        # Row 4: Two GSM SMS terminals
        sms_row = QHBoxLayout()
        sms_row.addWidget(self.sms_team)
        sms_row.addWidget(self.sms_public)
        main_layout.addLayout(sms_row)

    def update_snapshot(self, snapshot: DeviceSnapshot) -> None:
        """Render pure-data snapshot onto simulated hardware UI components."""
        # 1. LCD
        self.lcd.update_snapshot(snapshot)

        # 2. Logger
        if snapshot.logger_record:
            self.logger.append_record(snapshot.logger_record)

        # 3. Beacon
        self.beacon.set_mode(snapshot.beacon_mode)
        if snapshot.beacon_mode == "slow":
            self.beacon_status_lbl.setText("SLOW FLASH")
            self.beacon_status_lbl.setStyleSheet("color: #f59e0b; font-weight: bold;")
        elif snapshot.beacon_mode == "fast":
            self.beacon_status_lbl.setText("FAST FLASH")
            self.beacon_status_lbl.setStyleSheet("color: #ef4444; font-weight: bold;")
        else:
            self.beacon_status_lbl.setText("OFF")
            self.beacon_status_lbl.setStyleSheet("color: #64748b; font-weight: bold;")

        # 4. Siren
        self.siren.set_active(snapshot.siren_active)
        if snapshot.siren_active:
            self.siren_status_lbl.setText("SIREN ON")
            self.siren_status_lbl.setStyleSheet("color: #ef4444; font-weight: bold;")
        else:
            self.siren_status_lbl.setText("OFF")
            self.siren_status_lbl.setStyleSheet("color: #64748b; font-weight: bold;")

        # 5. Voice
        self.voice.update_voice(
            snapshot.voice_active,
            snapshot.voice_announcement_key,
            snapshot.voice_caption,
        )

        # 6 & 7. GSM SMS dispatch
        for msg in snapshot.dispatched_sms:
            if msg.channel == "sms_team":
                self.sms_team.add_message(msg)
            elif msg.channel == "sms_public":
                self.sms_public.add_message(msg)

    def reset(self, initial_snapshot: DeviceSnapshot) -> None:
        self.logger.clear()
        self.sms_team.clear()
        self.sms_public.clear()
        self.update_snapshot(initial_snapshot)

