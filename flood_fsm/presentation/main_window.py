"""
Main application window for the Flood Early Warning Station Moore Machine simulator.
Provides real-time dashboard controls, device station, charts, FSM visualization,
event logs, JFLAP string export, and automated scenario stepping.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QKeyCombination, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from flood_fsm.application.devices import DeviceSnapshot
from flood_fsm.application.simulator import FloodSimulator, LogEntry
from flood_fsm.data.loader import SystemConfig
from flood_fsm.presentation.audio import SirenAudioPlayer, VoiceAnnouncementPlayer
from flood_fsm.presentation.chart_widget import WaterLevelChartWidget
from flood_fsm.presentation.constants import ANNOUNCE_DURATION_MS, SIREN_DURATION_MS
from flood_fsm.presentation.device_panels import DeviceStationPanel
from flood_fsm.presentation.fsm_view import FSMVisualizerWidget
from flood_fsm.presentation.styles import DARK_THEME, LIGHT_THEME


class VerifyMachineDialog(QDialog):
    """Modal dialog displaying the formal Moore Machine totality and determinism matrix."""

    def __init__(self, config: SystemConfig, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Moore Machine Totality & Determinism Verification")
        self.resize(800, 480)

        layout = QVBoxLayout(self)

        is_valid, errors = config.machine.transitions, []
        # Check validation
        from flood_fsm.data.loader import validate_machine_totality_and_determinism
        is_valid_bool, val_errors = validate_machine_totality_and_determinism(
            states=config.machine.states,
            alphabet=config.machine.alphabet,
            transitions=config.machine.transitions,
            outputs=config.machine.outputs,
            state_outputs=config.machine.state_outputs,
            start_state=config.machine.start_state,
        )

        status_box = QFrame()
        status_box.setStyleSheet("background-color: #1e293b; border-radius: 6px; padding: 8px;")
        s_layout = QVBoxLayout(status_box)
        if is_valid_bool:
            lbl = QLabel("✔ Formal Machine Verification PASSED: TOTAL & DETERMINISTIC (63/63 pairs defined)")
            lbl.setStyleSheet("color: #4ade80; font-weight: bold; font-size: 13px;")
        else:
            lbl = QLabel(f"❌ Verification FAILED: {len(val_errors)} errors detected")
            lbl.setStyleSheet("color: #ef4444; font-weight: bold; font-size: 13px;")
        s_layout.addWidget(lbl)
        layout.addWidget(status_box)

        # 9x7 Transition Table
        table = QTableWidget(len(config.machine.states), len(config.machine.alphabet))
        table.setHorizontalHeaderLabels([f"{sym} ({config.thresholds.symbol_to_character.get(sym)})" for sym in config.machine.alphabet])
        table.setVerticalHeaderLabels([f"{st} [λ: {config.machine.state_outputs.get(st)}]" for st in config.machine.states])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        for r_idx, state_name in enumerate(config.machine.states):
            row_dict = config.machine.transitions.get(state_name, {})
            for c_idx, sym in enumerate(config.machine.alphabet):
                dest = row_dict.get(sym, "UNDEFINED")
                item = QTableWidgetItem(dest)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if dest == state_name:
                    item.setForeground(QColor("#94a3b8"))  # Self-loop
                else:
                    item.setForeground(QColor("#38bdf8"))
                    item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                table.setItem(r_idx, c_idx, item)

        layout.addWidget(table)

        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        layout.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)


class MainWindow(QMainWindow):
    """Primary GUI Dashboard for the Flood Early Warning Station Moore Machine."""

    def __init__(self, simulator: FloodSimulator, config: SystemConfig):
        super().__init__()
        self.simulator = simulator
        self.config = config
        self.is_dark_theme = True

        # Audio drivers
        self.audio_player = SirenAudioPlayer(self)
        self.voice_player = VoiceAnnouncementPlayer(self)
        self.voice_player.announcementFinished.connect(self._on_announcement_finished)

        # Alarm active duration timer (non-blocking QTimer safety fallback)
        self._alarm_timer = QTimer(self)
        self._alarm_timer.setSingleShot(True)
        self._alarm_timer.timeout.connect(self._on_alarm_timer_fired)
        self._alarm_active: bool = False

        # Scenario playback state
        self.active_scenario_readings: List[float] = []
        self.scenario_step_index = 0
        self.is_auto_playing = False
        self._auto_play_timer = QTimer(self)
        self._auto_play_timer.timeout.connect(self._on_auto_play_tick)

        self.setWindowTitle("Flood Early Warning Station — Moore Machine Controller")
        self.resize(1380, 880)
        self.setMinimumSize(1100, 720)

        self._init_ui()
        self._setup_shortcuts()
        self.apply_theme(self.is_dark_theme)

        # Register callback for simulator step notifications
        self.simulator.register_step_callback(self._on_simulator_step)

        # Render initial baseline state
        self._update_ui_state(self.simulator.current_snapshot, None)

    def _init_ui(self) -> None:
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(12, 10, 12, 10)
        main_layout.setSpacing(10)

        # 1. Top Control Room Header
        main_layout.addWidget(self._build_header())

        # 2. Main Content Splitter (Left: Controls & Devices, Right: Tabs with Chart, FSM, and Log)
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Column Panel (Width ~ 480px)
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(10)

        left_layout.addWidget(self._build_reading_input_panel())
        left_layout.addWidget(self._build_scenario_panel())
        left_layout.addWidget(self._build_device_station_panel())
        left_layout.addStretch()

        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setWidget(left_panel)
        left_scroll.setMinimumWidth(440)
        left_scroll.setMaximumWidth(540)
        splitter.addWidget(left_scroll)

        # Right Column: Tabbed View (Hydrograph Chart, FSM Visualizer, Event Table, Machine Strings)
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        right_layout.addWidget(self._build_metrics_panel())
        right_layout.addWidget(self._build_tabs())
        right_layout.addWidget(self._build_string_display_panel())

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(1, 3)

        main_layout.addWidget(splitter)

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("headerFrame")
        header.setStyleSheet("""
            QFrame#headerFrame {
                background-color: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 8px;
                padding: 6px 12px;
            }
        """)
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(10, 4, 10, 4)

        # Title & Subtitle
        title_box = QVBoxLayout()
        title = QLabel("HYDRO-FLOODWATCH : EARLY WARNING STATION")
        title.setStyleSheet("font-size: 15px; font-weight: bold; color: #38bdf8; letter-spacing: 0.5px;")
        sub = QLabel("Deterministic Moore Machine Controller  M = (Q, Σ, Δ, δ, λ, q₀) — Marikina River Standard")
        sub.setStyleSheet("font-size: 11px; color: #94a3b8;")
        title_box.addWidget(title)
        title_box.addWidget(sub)
        h_layout.addLayout(title_box)

        h_layout.addStretch()

        # State Badge
        self.state_badge = QLabel("STATE: NORMAL")
        self.state_badge.setStyleSheet("""
            background-color: #64748b;
            color: #ffffff;
            font-size: 13px;
            font-weight: bold;
            padding: 6px 14px;
            border-radius: 6px;
        """)
        h_layout.addWidget(self.state_badge)

        # Output Badge
        self.output_badge = QLabel("OUTPUT: MONITOR")
        self.output_badge.setStyleSheet("""
            background-color: #1e293b;
            color: #fef08a;
            border: 1px solid #334155;
            font-size: 13px;
            font-weight: bold;
            padding: 6px 12px;
            border-radius: 6px;
        """)
        h_layout.addWidget(self.output_badge)

        # Siren Mute Toggle
        self.btn_mute = QPushButton("🔊 Audio ON")
        self.btn_mute.setObjectName("muteBtn")
        self.btn_mute.setCheckable(True)
        self.btn_mute.clicked.connect(self._toggle_audio_mute)
        h_layout.addWidget(self.btn_mute)

        # Theme Toggle
        self.btn_theme = QPushButton("🌓 Theme")
        self.btn_theme.clicked.connect(self._toggle_theme)
        h_layout.addWidget(self.btn_theme)

        # Totality Verification Button
        btn_verify = QPushButton("🔍 Verify Machine")
        btn_verify.clicked.connect(self._open_verify_dialog)
        h_layout.addWidget(btn_verify)

        # JFLAP Export Button
        btn_export = QPushButton("💾 Export to JFLAP")
        btn_export.clicked.connect(self._export_to_jflap)
        h_layout.addWidget(btn_export)

        return header

    def _build_reading_input_panel(self) -> QGroupBox:
        group = QGroupBox("WATER LEVEL READING SENSOR (METERS)")
        layout = QVBoxLayout(group)
        layout.setSpacing(8)

        row1 = QHBoxLayout()
        lbl = QLabel("Level (m):")
        lbl.setStyleSheet("font-weight: bold;")
        self.spin_reading = QDoubleSpinBox()
        self.spin_reading.setRange(self.config.thresholds.min_level, self.config.thresholds.max_level)
        self.spin_reading.setDecimals(1)
        self.spin_reading.setSingleStep(0.1)
        self.spin_reading.setValue(14.2)
        self.spin_reading.setMinimumWidth(90)

        self.btn_submit = QPushButton("Submit Reading (Enter)")
        self.btn_submit.clicked.connect(self._on_submit_reading)

        row1.addWidget(lbl)
        row1.addWidget(self.spin_reading)
        row1.addWidget(self.btn_submit)
        layout.addLayout(row1)

        # Quick adjust increment buttons
        adjust_row = QHBoxLayout()
        adjust_row.addWidget(QLabel("Quick Adjust:"))
        for delta in [-1.0, -0.5, -0.1, +0.1, +0.5, +1.0]:
            btn = QPushButton(f"{delta:+.1f}")
            btn.setStyleSheet("padding: 3px 6px; font-size: 11px;")
            btn.clicked.connect(lambda _, d=delta: self._quick_adjust(d))
            adjust_row.addWidget(btn)
        layout.addLayout(adjust_row)

        # Manual Symbol Injector Control (Section 6.l)
        inject_row = QHBoxLayout()
        inject_lbl = QLabel("Inject Symbol:")
        inject_lbl.setStyleSheet("font-weight: bold; color: #cbd5e1;")
        self.combo_inject = QComboBox()
        for sym in self.config.machine.alphabet:
            ch = self.config.thresholds.symbol_to_character.get(sym, sym.lower()[:1])
            self.combo_inject.addItem(f"{sym} ('{ch}')", sym)

        self.btn_inject = QPushButton("Inject")
        self.btn_inject.clicked.connect(self._on_inject_symbol)

        inject_row.addWidget(inject_lbl)
        inject_row.addWidget(self.combo_inject)
        inject_row.addWidget(self.btn_inject)
        layout.addLayout(inject_row)

        return group

    def _build_scenario_panel(self) -> QGroupBox:
        group = QGroupBox("SCENARIO SIMULATOR & PLAYBACK")
        layout = QVBoxLayout(group)
        layout.setSpacing(6)

        # Scenario dropdown
        self.combo_scenarios = QComboBox()
        for s in self.config.scenarios:
            self.combo_scenarios.addItem(s.name, s.id)

        layout.addWidget(self.combo_scenarios)

        self.scenario_desc = QLabel(self.config.scenarios[0].description)
        self.scenario_desc.setWordWrap(True)
        self.scenario_desc.setStyleSheet("color: #94a3b8; font-size: 11px;")
        layout.addWidget(self.scenario_desc)

        self.combo_scenarios.currentIndexChanged.connect(self._on_scenario_changed)

        # Controls row
        btn_row = QHBoxLayout()
        self.btn_load_scenario = QPushButton("Load")
        self.btn_load_scenario.clicked.connect(self._on_load_scenario)

        self.btn_step = QPushButton("Step (Space)")
        self.btn_step.clicked.connect(self._on_step_scenario)

        self.btn_autoplay = QPushButton("Auto-Play")
        self.btn_autoplay.clicked.connect(self._on_toggle_autoplay)

        self.btn_reset = QPushButton("Reset (Ctrl+R)")
        self.btn_reset.setStyleSheet("background-color: #475569; border-color: #334155;")
        self.btn_reset.clicked.connect(self._on_reset)

        btn_row.addWidget(self.btn_load_scenario)
        btn_row.addWidget(self.btn_step)
        btn_row.addWidget(self.btn_autoplay)
        btn_row.addWidget(self.btn_reset)
        layout.addLayout(btn_row)

        # Speed slider
        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("Speed:"))
        self.slider_speed = QSlider(Qt.Orientation.Horizontal)
        self.slider_speed.setRange(200, 2000)
        self.slider_speed.setValue(800)
        self.slider_speed.setInvertedAppearance(True)  # Left = slower, Right = faster
        self.slider_speed.valueChanged.connect(self._on_speed_changed)
        speed_row.addWidget(self.slider_speed)
        self.lbl_speed = QLabel("0.8s")
        speed_row.addWidget(self.lbl_speed)
        layout.addLayout(speed_row)

        return group

    def _build_device_station_panel(self) -> QWidget:
        self.device_station = DeviceStationPanel()
        return self.device_station

    def _build_metrics_panel(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("metricsFrame")
        frame.setStyleSheet("""
            QFrame#metricsFrame {
                background-color: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 8px;
                padding: 6px;
            }
        """)
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(10, 6, 10, 6)

        self.lbl_metric_time = self._create_metric_item("TIME", "00:00")
        self.lbl_metric_step = self._create_metric_item("STEP", "0")
        self.lbl_metric_level = self._create_metric_item("READING (h)", "--.- m")
        self.lbl_metric_prev = self._create_metric_item("PREVIOUS", "--.- m")
        self.lbl_metric_rate = self._create_metric_item("RATE (r)", "+0.0 m/min")
        self.lbl_metric_sym = self._create_metric_item("SYMBOL (Σ)", "--")

        for m_widget in [
            self.lbl_metric_time,
            self.lbl_metric_step,
            self.lbl_metric_level,
            self.lbl_metric_prev,
            self.lbl_metric_rate,
            self.lbl_metric_sym,
        ]:
            layout.addWidget(m_widget)

        return frame

    def _create_metric_item(self, label: str, default_val: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 2, 4, 2)
        v.setSpacing(1)
        l_lbl = QLabel(label)
        l_lbl.setStyleSheet("font-size: 10px; color: #94a3b8; font-weight: bold;")
        v_lbl = QLabel(default_val)
        v_lbl.setObjectName("valLabel")
        v_lbl.setStyleSheet("font-size: 14px; color: #38bdf8; font-weight: bold;")
        v.addWidget(l_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        v.addWidget(v_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        return w

    def _set_metric_val(self, item_widget: QWidget, val_text: str, color_hex: Optional[str] = None) -> None:
        lbl = item_widget.findChild(QLabel, "valLabel")
        if lbl:
            lbl.setText(val_text)
            if color_hex:
                lbl.setStyleSheet(f"font-size: 14px; color: {color_hex}; font-weight: bold;")

    def _build_tabs(self) -> QTabWidget:
        self.tabs = QTabWidget()

        # Tab 1: Water Level Hydrograph Chart
        self.chart_widget = WaterLevelChartWidget(
            prep_threshold=self.config.thresholds.prep,
            critical_threshold=self.config.thresholds.critical,
            forced_threshold=self.config.thresholds.forced,
        )
        self.tabs.addTab(self.chart_widget, "📈 Water Level Hydrograph")

        # Tab 2: FSM Visualizer Diagram
        self.fsm_view = FSMVisualizerWidget(
            states=self.config.machine.states,
            state_outputs=self.config.machine.state_outputs,
            state_colors=self.config.machine.state_colors,
        )
        self.tabs.addTab(self.fsm_view, "🔄 Moore Machine State Diagram")

        # Tab 3: Event Log Table
        self.tabs.addTab(self._build_log_table_tab(), "📋 Event Execution Log")

        # Tab 4: Symbol Legend & Help
        self.tabs.addTab(self._build_legend_tab(), "ℹ Symbol Alphabet Legend")

        return self.tabs

    def _build_log_table_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(6, 6, 6, 6)

        # Toolbar
        tbar = QHBoxLayout()
        btn_export_csv = QPushButton("Export Log (CSV)")
        btn_export_csv.clicked.connect(self._export_log_csv)
        btn_clear_log = QPushButton("Clear Log View")
        btn_clear_log.clicked.connect(self._clear_log_table)

        tbar.addWidget(QLabel("Recorded State Transitions & Dispatched Hardware Events:"))
        tbar.addStretch()
        tbar.addWidget(btn_export_csv)
        tbar.addWidget(btn_clear_log)
        layout.addLayout(tbar)

        self.table_log = QTableWidget(0, 9)
        self.table_log.setHorizontalHeaderLabels([
            "Step", "Time", "Reading (h)", "Rate (r)", "Symbol",
            "From State", "To State", "Output (λ)", "Dispatched SMS / Notes"
        ])
        self.table_log.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table_log.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table_log)

        return tab

    def _build_legend_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)

        title = QLabel("MOORE MACHINE INPUT ALPHABET (Σ) & SINGLE-CHARACTER JFLAP MAPPING")
        title.setStyleSheet("font-size: 13px; font-weight: bold; color: #38bdf8;")
        layout.addWidget(title)

        legend_table = QTableWidget(7, 3)
        legend_table.setHorizontalHeaderLabels(["Symbol", "JFLAP Char", "Definition / Operational Trigger"])
        legend_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        legend_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

        legend_rows = [
            ("L0", "a", "h < 15.0 m and h > prev: Below prep level, rising"),
            ("L1", "b", "15.0 m <= h < 16.0 m: Preparation range, alerts emergency responders"),
            ("L2", "c", "16.0 m <= h < 18.0 m: Critical flood range, triggers mandatory evacuation"),
            ("L3", "d", "h >= 18.0 m: Catastrophic critical flood level, forced evacuation with continuous alarm"),
            ("R",  "r", "15.0 m <= h < 18.0 m and (h - prev) >= 0.5 m/min: Rapid flash surge, immediate evacuation"),
            ("D",  "s", "h < 15.0 m and h <= prev: Below prep level, steady or falling water level"),
            ("T",  "t", "Automatic 30-second timer expiration after entering Evac or Surge, silences siren and voice"),
        ]

        for r_idx, (sym, ch, desc) in enumerate(legend_rows):
            item_sym = QTableWidgetItem(sym)
            item_sym.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            item_sym.setForeground(QColor("#38bdf8"))
            item_ch = QTableWidgetItem(ch)
            item_ch.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
            item_ch.setForeground(QColor("#fef08a"))
            item_desc = QTableWidgetItem(desc)

            legend_table.setItem(r_idx, 0, item_sym)
            legend_table.setItem(r_idx, 1, item_ch)
            legend_table.setItem(r_idx, 2, item_desc)

        layout.addWidget(legend_table)
        return tab

    def _build_string_display_panel(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("stringFrame")
        frame.setStyleSheet("""
            QFrame#stringFrame {
                background-color: #0f172a;
                border: 1px solid #1e293b;
                border-radius: 8px;
                padding: 6px 10px;
            }
        """)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        # JFLAP Symbol String Row
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("JFLAP Input String:"))
        self.edit_jflap_str = QLineEdit()
        self.edit_jflap_str.setReadOnly(True)
        self.edit_jflap_str.setPlaceholderText("(empty)")
        self.edit_jflap_str.setStyleSheet("font-family: monospace; font-weight: bold; color: #fef08a;")
        btn_copy_jflap = QPushButton("Copy JFLAP String")
        btn_copy_jflap.clicked.connect(self._copy_jflap_string)

        row1.addWidget(self.edit_jflap_str)
        row1.addWidget(btn_copy_jflap)
        layout.addLayout(row1)

        # Output String Row
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Output String:"))
        self.edit_output_str = QLineEdit()
        self.edit_output_str.setReadOnly(True)
        self.edit_output_str.setPlaceholderText("(empty)")
        self.edit_output_str.setStyleSheet("font-family: monospace; color: #4ade80;")
        row2.addWidget(self.edit_output_str)
        layout.addLayout(row2)

        return frame

    def _setup_shortcuts(self) -> None:
        # Submit: Enter
        QShortcut(QKeySequence(Qt.Key.Key_Return), self, self._on_submit_reading)
        # Step: Space
        QShortcut(QKeySequence(Qt.Key.Key_Space), self, self._on_step_scenario)
        # Step: F6
        QShortcut(QKeySequence(Qt.Key.Key_F6), self, self._on_step_scenario)
        # Reset: Ctrl+R
        QShortcut(QKeySequence("Ctrl+R"), self, self._on_reset)

    # -------------------------------------------------------------
    # UI Actions & Simulation Stepping
    # -------------------------------------------------------------
    def _quick_adjust(self, delta: float) -> None:
        curr = self.spin_reading.value()
        new_val = round(curr + delta, 1)
        self.spin_reading.setValue(new_val)

    def _on_submit_reading(self) -> None:
        if self._alarm_active:
            print("[SUBMIT BLOCKED] Waiting for current evacuation announcement to complete.")
            return

        if self.simulator.pending_timer_event:
            self.simulator.execute_pending_timer_event()

        val = self.spin_reading.value()
        try:
            results = self.simulator.process_reading(val, defer_timer=True)
            self._check_and_arm_alarm_timer(results)
        except Exception as exc:
            QMessageBox.warning(self, "Invalid Reading", str(exc))

    def _on_inject_symbol(self) -> None:
        if self._alarm_active:
            print("[INJECT BLOCKED] Waiting for current evacuation announcement to complete.")
            return

        if self.simulator.pending_timer_event:
            self.simulator.execute_pending_timer_event()

        sym = self.combo_inject.currentData()
        try:
            results = self.simulator.inject_symbol(sym, defer_timer=True)
            self._check_and_arm_alarm_timer(results)
        except Exception as exc:
            QMessageBox.warning(self, "Injection Error", str(exc))

    def _on_scenario_changed(self, index: int) -> None:
        if 0 <= index < len(self.config.scenarios):
            self.scenario_desc.setText(self.config.scenarios[index].description)

    def _on_load_scenario(self) -> None:
        idx = self.combo_scenarios.currentIndex()
        if 0 <= idx < len(self.config.scenarios):
            scen = self.config.scenarios[idx]
            self._on_reset()
            self.active_scenario_readings = list(scen.readings)
            self.scenario_step_index = 0
            if self.active_scenario_readings:
                self.spin_reading.setValue(self.active_scenario_readings[0])

    def _on_step_scenario(self) -> None:
        if self._alarm_active:
            print("[STEP BLOCKED] Waiting for current evacuation announcement to complete.")
            return

        if not self.active_scenario_readings:
            self._on_load_scenario()
            return

        if self.simulator.pending_timer_event:
            self.simulator.execute_pending_timer_event()

        if self.scenario_step_index < len(self.active_scenario_readings):
            val = self.active_scenario_readings[self.scenario_step_index]
            self.spin_reading.setValue(val)
            results = self.simulator.process_reading(val, defer_timer=True)
            self.scenario_step_index += 1
            if self.scenario_step_index < len(self.active_scenario_readings):
                self.spin_reading.setValue(self.active_scenario_readings[self.scenario_step_index])
            self._check_and_arm_alarm_timer(results)

    def _check_and_arm_alarm_timer(self, results: List[Tuple[LogEntry, DeviceSnapshot]]) -> None:
        """Hold active alarm states (SURGE, ALARM) until the voice announcement finishes speaking."""
        if not results:
            return
        last_entry, last_snap = results[-1]
        if last_snap.output_code in ("SURGE", "ALARM"):
            self._alarm_active = True
            print(f"[ALARM] Machine entered {last_snap.state} ({last_snap.output_code}). Playing announcement to completion.")

            self.btn_step.setEnabled(False)
            self.btn_step.setText("📢 Announcing...")
            self.btn_submit.setEnabled(False)
            self.btn_inject.setEnabled(False)
            self.spin_reading.setEnabled(False)

            if self.is_auto_playing:
                self._auto_play_timer.stop()

            # Safety fallback timer (25s) in case speech engine audio subsystem hangs
            self._alarm_timer.stop()
            self._alarm_timer.start(25000)

    def _on_announcement_finished(self) -> None:
        """Called when the recorded voice announcement finishes speaking completely."""
        print("[ALARM] Announcement finished speaking completely. Transitioning now.")
        self._alarm_timer.stop()
        self._alarm_active = False

        self.btn_step.setEnabled(True)
        self.btn_step.setText("Step (Space)")
        self.btn_submit.setEnabled(True)
        self.btn_inject.setEnabled(True)
        self.spin_reading.setEnabled(True)

        # Transition pending timer event T (e.g. from Surge/Evac to Silenced)
        if self.simulator.pending_timer_event:
            print("[ALARM] Executing pending timer event T to Silenced state.")
            self.simulator.execute_pending_timer_event()

        if self.is_auto_playing:
            if self.scenario_step_index < len(self.active_scenario_readings):
                self._auto_play_timer.start(self.slider_speed.value())
            else:
                self._stop_autoplay()

    def _on_alarm_timer_fired(self) -> None:
        """Safety fallback if announcementFinished did not trigger within 25 seconds."""
        print("[ALARM WARNING] Safety fallback timer fired.")
        self._on_announcement_finished()

    def _on_toggle_autoplay(self) -> None:
        if self.is_auto_playing:
            self._stop_autoplay()
        else:
            if not self.active_scenario_readings:
                self._on_load_scenario()
            self.is_auto_playing = True
            self.btn_autoplay.setText("Pause")
            self.btn_autoplay.setStyleSheet("background-color: #f59e0b; border-color: #d97706;")
            self._auto_play_timer.start(self.slider_speed.value())

    def _stop_autoplay(self) -> None:
        self.is_auto_playing = False
        self._auto_play_timer.stop()
        self.btn_autoplay.setText("Auto-Play")
        self.btn_autoplay.setStyleSheet("")

    def _on_auto_play_tick(self) -> None:
        if self._alarm_active:
            return
        if self.scenario_step_index < len(self.active_scenario_readings):
            self._on_step_scenario()
        else:
            self._stop_autoplay()

    def _on_speed_changed(self, val: int) -> None:
        sec = val / 1000.0
        self.lbl_speed.setText(f"{sec:.1f}s")
        if self.is_auto_playing and not self._alarm_active:
            self._auto_play_timer.setInterval(val)

    def _on_reset(self) -> None:
        self._alarm_timer.stop()
        self._alarm_active = False
        self._stop_autoplay()
        self.btn_step.setEnabled(True)
        self.btn_step.setText("Step (Space)")
        self.btn_submit.setEnabled(True)
        self.btn_inject.setEnabled(True)
        self.spin_reading.setEnabled(True)
        self.simulator.reset()
        self.chart_widget.reset_chart()
        self.fsm_view.reset()
        self.audio_player.stop_siren()
        self.voice_player.stop_announcement()
        self.table_log.setRowCount(0)
        self.scenario_step_index = 0
        init_snap = self.simulator.current_snapshot
        self.device_station.reset(init_snap)
        self._update_ui_state(init_snap, None)

    def _on_simulator_step(self, entry: LogEntry, snapshot: DeviceSnapshot) -> None:
        """Called synchronously when simulator finishes executing a step."""
        self._update_ui_state(snapshot, entry)

        # Update chart if reading exists
        if entry.reading is not None:
            self.chart_widget.add_reading_point(self.simulator.simulated_minutes, entry.reading)

        # Update FSM diagram
        self.fsm_view.set_current_state(entry.to_state, entry.from_state)

        # Update Device station
        self.device_station.update_snapshot(snapshot)

        # Audio siren control
        if snapshot.siren_active:
            self.audio_player.start_siren()
        else:
            self.audio_player.stop_siren()

        # Audio voice announcement control
        if snapshot.voice_active and snapshot.voice_caption:
            loop = (snapshot.output_code == "FORCED")
            self.voice_player.play_announcement(snapshot.voice_caption, loop=loop)
        else:
            self.voice_player.stop_announcement()

        # Append to log table
        self._append_log_table_row(entry)

    def _update_ui_state(self, snapshot: DeviceSnapshot, entry: Optional[LogEntry]) -> None:
        # Header badges
        state_color = self.config.machine.state_colors.get(snapshot.state, "#64748b")
        self.state_badge.setText(f"STATE: {snapshot.state.upper()}")
        self.state_badge.setStyleSheet(f"""
            background-color: {state_color};
            color: #ffffff;
            font-size: 13px;
            font-weight: bold;
            padding: 6px 14px;
            border-radius: 6px;
        """)

        self.output_badge.setText(f"OUTPUT: {snapshot.output_code}")

        # Metrics bar
        time_str = entry.time_str if entry else "00:00"
        step_str = str(entry.step) if entry else "0"
        self._set_metric_val(self.lbl_metric_time, time_str)
        self._set_metric_val(self.lbl_metric_step, step_str)

        if self.simulator.current_reading is not None:
            self._set_metric_val(self.lbl_metric_level, f"{self.simulator.current_reading:.1f} m")
        else:
            self._set_metric_val(self.lbl_metric_level, "--.- m")

        if self.simulator.previous_reading is not None:
            self._set_metric_val(self.lbl_metric_prev, f"{self.simulator.previous_reading:.1f} m")
        else:
            self._set_metric_val(self.lbl_metric_prev, "--.- m")

        if self.simulator.current_rate is not None:
            rate_color = "#ef4444" if self.simulator.current_rate >= self.config.thresholds.rapid_rise_min else "#38bdf8"
            self._set_metric_val(self.lbl_metric_rate, f"{self.simulator.current_rate:+.1f} m/min", rate_color)
        else:
            self._set_metric_val(self.lbl_metric_rate, "+0.0 m/min")

        if entry:
            self._set_metric_val(self.lbl_metric_sym, f"{entry.symbol} ('{entry.symbol_char}')")
        else:
            self._set_metric_val(self.lbl_metric_sym, "--")

        # JFLAP & Output strings
        self.edit_jflap_str.setText(self.simulator.fsm.get_jflap_string())
        self.edit_output_str.setText(self.simulator.fsm.get_output_string())

    def _append_log_table_row(self, entry: LogEntry) -> None:
        row = self.table_log.rowCount()
        self.table_log.insertRow(row)

        items = [
            str(entry.step),
            entry.time_str,
            f"{entry.reading:.1f}" if entry.reading is not None else "--",
            f"{entry.rate:+.1f}" if entry.rate is not None else "--",
            f"{entry.symbol} ('{entry.symbol_char}')",
            entry.from_state,
            entry.to_state,
            entry.output,
            entry.sms_summary,
        ]

        for col, text in enumerate(items):
            item = QTableWidgetItem(text)
            if col in (0, 1, 2, 3, 4):
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if entry.is_timer_event:
                item.setForeground(QColor("#facc15"))  # Yellow for automatic timer
            elif entry.symbol in ("R", "L3"):
                item.setForeground(QColor("#f87171"))  # Red for high severity
            self.table_log.setItem(row, col, item)

        self.table_log.scrollToBottom()

    def _clear_log_table(self) -> None:
        self.table_log.setRowCount(0)

    def _export_log_csv(self) -> None:
        if not self.simulator.log_history:
            QMessageBox.information(self, "Export Log", "Log is currently empty.")
            return

        file_path, _ = QFileDialog.getSaveFileName(
            self, "Export Simulation Log to CSV", "flood_simulation_log.csv", "CSV Files (*.csv)"
        )
        if not file_path:
            return

        try:
            with open(file_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "Step", "Time", "Reading_m", "Rate_m_min", "Symbol", "JFLAP_Char",
                    "From_State", "To_State", "Output", "Dispatched_SMS"
                ])
                for entry in self.simulator.log_history:
                    writer.writerow([
                        entry.step,
                        entry.time_str,
                        f"{entry.reading:.1f}" if entry.reading is not None else "",
                        f"{entry.rate:+.1f}" if entry.rate is not None else "",
                        entry.symbol,
                        entry.symbol_char,
                        entry.from_state,
                        entry.to_state,
                        entry.output,
                        entry.sms_summary,
                    ])
            QMessageBox.information(self, "Export Complete", f"Successfully exported log to:\n{file_path}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", f"Failed to write CSV: {exc}")

    def _copy_jflap_string(self) -> None:
        text = self.edit_jflap_str.text()
        if text:
            QApplication.clipboard().setText(text)
            QMessageBox.information(self, "Copied", f"Copied JFLAP string to clipboard:\n\n{text}")

    def _open_verify_dialog(self) -> None:
        dlg = VerifyMachineDialog(self.config, self)
        dlg.exec()

    def _export_to_jflap(self) -> None:
        xml_str = self.simulator.fsm.export_to_jflap_xml()
        file_path, _ = QFileDialog.getSaveFileName(
            self, "Save JFLAP Moore Machine XML", "flood_early_warning_machine.jff", "JFLAP Files (*.jff);;XML Files (*.xml)"
        )
        if not file_path:
            return

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(xml_str)
            QMessageBox.information(
                self, "Export Successful",
                f"Successfully exported JFLAP Moore machine to:\n{file_path}\n\nYou can now open this directly in JFLAP."
            )
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", f"Error saving JFLAP XML: {exc}")

    def _toggle_audio_mute(self) -> None:
        muted = self.btn_mute.isChecked()
        self.audio_player.set_muted(muted)
        self.voice_player.set_muted(muted)
        if muted:
            self.btn_mute.setText("🔇 Audio Muted")
            self.btn_mute.setStyleSheet("background-color: #475569;")
        else:
            self.btn_mute.setText("🔊 Audio ON")
            self.btn_mute.setStyleSheet("")

    def _toggle_theme(self) -> None:
        self.is_dark_theme = not self.is_dark_theme
        self.apply_theme(self.is_dark_theme)

    def apply_theme(self, is_dark: bool) -> None:
        if is_dark:
            self.setStyleSheet(DARK_THEME)
            self.chart_widget.apply_theme(True)
        else:
            self.setStyleSheet(LIGHT_THEME)
            self.chart_widget.apply_theme(False)

    def closeEvent(self, event) -> None:
        self._alarm_timer.stop()
        self.audio_player.cleanup()
        self.voice_player.stop_announcement()
        super().closeEvent(event)

