"""
FSM visualizer component using QGraphicsScene and QGraphicsView.
Renders the 9-state Moore Machine state diagram arranged in three operational tiers,
highlighting the active state and last executed transition.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QVBoxLayout,
    QWidget,
)


class StateNodeItem(QGraphicsRectItem):
    """Visual graphical node representing a Moore Machine state Q."""

    def __init__(
        self,
        name: str,
        output_code: str,
        base_color_hex: str,
        x: float,
        y: float,
        w: float = 140.0,
        h: float = 65.0,
    ):
        super().__init__(0, 0, w, h)
        self.setPos(x, y)
        self.name = name
        self.output_code = output_code
        self.base_color = QColor(base_color_hex)
        self.is_active = False

        self.setZValue(10)

    def set_active(self, active: bool) -> None:
        self.is_active = active
        self.update()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()

        if self.is_active:
            # Active glowing background
            brush = QBrush(self.base_color)
            pen = QPen(QColor("#ffffff"), 3.5)
        else:
            # Dimmed inactive background
            fill_color = QColor(self.base_color)
            fill_color.setAlpha(45)
            brush = QBrush(fill_color)
            border_color = QColor(self.base_color)
            border_color.setAlpha(180)
            pen = QPen(border_color, 1.8)

        painter.setBrush(brush)
        painter.setPen(pen)
        painter.drawRoundedRect(rect, 8.0, 8.0)

        # Draw State Name
        text_color = QColor("#ffffff") if self.is_active else QColor("#cbd5e1")
        painter.setPen(text_color)
        font_name = QFont("Segoe UI", 10, QFont.Weight.Bold)
        painter.setFont(font_name)

        name_rect = QRectF(rect.x() + 4, rect.y() + 6, rect.width() - 8, 22)
        painter.drawText(name_rect, Qt.AlignmentFlag.AlignCenter, self.name)

        # Draw Output code badge
        out_rect = QRectF(rect.x() + 10, rect.y() + 32, rect.width() - 20, 22)
        badge_bg = QColor("#000000")
        badge_bg.setAlpha(120 if self.is_active else 80)
        painter.setBrush(QBrush(badge_bg))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(out_rect, 4.0, 4.0)

        badge_text_color = QColor("#fef08a") if self.is_active else QColor("#94a3b8")
        painter.setPen(badge_text_color)
        font_out = QFont("Segoe UI", 9, QFont.Weight.Bold)
        painter.setFont(font_out)
        painter.drawText(out_rect, Qt.AlignmentFlag.AlignCenter, f"λ: {self.output_code}")


class TransitionArrowItem(QGraphicsPathItem):
    """Directed connection arrow between states with label."""

    def __init__(
        self,
        from_node: StateNodeItem,
        to_node: StateNodeItem,
        label: str,
        offset_y: float = 0.0,
        curve_dir: float = 0.0,
    ):
        super().__init__()
        self.from_node = from_node
        self.to_node = to_node
        self.label = label
        self.offset_y = offset_y
        self.curve_dir = curve_dir
        self.is_highlighted = False

        self.setZValue(5)
        self._update_path()

    def set_highlighted(self, highlight: bool) -> None:
        self.is_highlighted = highlight
        self._update_path()
        self.update()

    def _update_path(self) -> None:
        p1 = self.from_node.pos() + QPointF(70.0, 32.5 + self.offset_y)
        p2 = self.to_node.pos() + QPointF(70.0, 32.5 + self.offset_y)

        path = QPainterPath()
        path.moveTo(p1)

        if self.from_node == self.to_node:
            # Self-loop
            path.cubicTo(
                p1.x() - 40, p1.y() - 50,
                p1.x() + 40, p1.y() - 50,
                p1.x() + 20, p1.y() - 10
            )
        elif abs(self.curve_dir) > 0.01:
            ctrl = (p1 + p2) * 0.5 + QPointF(0, self.curve_dir)
            path.quadTo(ctrl, p2)
        else:
            path.lineTo(p2)

        self.setPath(path)

        if self.is_highlighted:
            self.setPen(QPen(QColor("#38bdf8"), 3.0, Qt.PenStyle.SolidLine))
        else:
            dim_pen = QPen(QColor("#475569"), 1.2, Qt.PenStyle.SolidLine)
            self.setPen(dim_pen)


class FSMVisualizerWidget(QWidget):
    """Interactive FSM graph visualization canvas."""

    def __init__(
        self,
        states: List[str],
        state_outputs: Dict[str, str],
        state_colors: Dict[str, str],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.states = states
        self.state_outputs = state_outputs
        self.state_colors = state_colors

        self.node_items: Dict[str, StateNodeItem] = {}
        self.edge_items: List[TransitionArrowItem] = []

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scene = QGraphicsScene(self)
        self.scene.setSceneRect(0, 0, 820, 480)

        self.view = QGraphicsView(self.scene)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        layout.addWidget(self.view)

        self._build_diagram()

    def _build_diagram(self) -> None:
        # 1. Background grouping tiers (matching PDF diagram page 6)
        # Tier 1: No order in force
        tier1_rect = self.scene.addRect(20, 20, 780, 120, QPen(QColor("#64748b"), 1.5, Qt.PenStyle.DashLine), QBrush(QColor(15, 23, 42, 100)))
        t1_label = self.scene.addSimpleText("TIER 1: No Order In Force (Normal / Prep)", QFont("Segoe UI", 9, QFont.Weight.Bold))
        t1_label.setBrush(QBrush(QColor("#94a3b8")))
        t1_label.setPos(30, 24)

        # Tier 2: Evacuation Siren On
        tier2_rect = self.scene.addRect(20, 160, 780, 125, QPen(QColor("#ef4444"), 1.5, Qt.PenStyle.DashLine), QBrush(QColor(15, 23, 42, 100)))
        t2_label = self.scene.addSimpleText("TIER 2: Mandatory Evacuation (Siren ON: Surge / Evac / Forced)", QFont("Segoe UI", 9, QFont.Weight.Bold))
        t2_label.setBrush(QBrush(QColor("#f87171")))
        t2_label.setPos(30, 164)

        # Tier 3: Order in force, siren off
        tier3_rect = self.scene.addRect(20, 305, 780, 140, QPen(QColor("#10b981"), 1.5, Qt.PenStyle.DashLine), QBrush(QColor(15, 23, 42, 100)))
        t3_label = self.scene.addSimpleText("TIER 3: Order In Force, Siren Off (Silenced / Recovery / Clearing)", QFont("Segoe UI", 9, QFont.Weight.Bold))
        t3_label.setBrush(QBrush(QColor("#34d399")))
        t3_label.setPos(30, 309)

        # 2. State node positions
        positions = {
            # Tier 1
            "Normal": (70.0, 55.0),
            "Prep": (340.0, 55.0),
            "PrepClear": (610.0, 55.0),
            # Tier 2
            "Surge": (70.0, 195.0),
            "Evac": (340.0, 195.0),
            "Forced": (610.0, 195.0),
            # Tier 3
            "Clearing": (70.0, 350.0),
            "Silenced": (340.0, 350.0),
            "Recovery": (610.0, 350.0),
        }

        for st in self.states:
            pos = positions.get(st, (100.0, 100.0))
            out_code = self.state_outputs.get(st, "")
            color_hex = self.state_colors.get(st, "#64748b")
            node = StateNodeItem(st, out_code, color_hex, pos[0], pos[1])
            self.scene.addItem(node)
            self.node_items[st] = node

        # 3. Add key transition indicator arrows
        key_transitions = [
            ("Normal", "Prep", "L1"),
            ("Prep", "PrepClear", "L0, D"),
            ("PrepClear", "Prep", "L1"),
            ("PrepClear", "Normal", "D"),
            ("Normal", "Surge", "R"),
            ("Prep", "Surge", "R"),
            ("Prep", "Evac", "L2"),
            ("Surge", "Silenced", "T"),
            ("Evac", "Silenced", "T"),
            ("Silenced", "Recovery", "L0, L1, D"),
            ("Recovery", "Clearing", "D"),
            ("Clearing", "Normal", "D"),
            ("Recovery", "Silenced", "L2"),
            ("Clearing", "Recovery", "L0, L1"),
            ("Silenced", "Surge", "R"),
            ("Recovery", "Surge", "R"),
            ("Clearing", "Surge", "R"),
            ("Silenced", "Forced", "L3"),
            ("Forced", "Silenced", "L2"),
            ("Forced", "Recovery", "L0, L1, D"),
        ]

        for from_s, to_s, lbl in key_transitions:
            if from_s in self.node_items and to_s in self.node_items:
                arrow = TransitionArrowItem(self.node_items[from_s], self.node_items[to_s], lbl)
                self.scene.addItem(arrow)
                self.edge_items.append(arrow)

        # Highlight default start state
        self.set_current_state("Normal")

    def set_current_state(self, current_state: str, from_state: Optional[str] = None) -> None:
        """Highlight active state node and recent transition edge."""
        for name, node in self.node_items.items():
            node.set_active(name == current_state)

        # Highlight connecting arrow if exists
        for edge in self.edge_items:
            if from_state and edge.from_node.name == from_state and edge.to_node.name == current_state:
                edge.set_highlighted(True)
            else:
                edge.set_highlighted(False)

        self.scene.update()

    def reset(self) -> None:
        self.set_current_state("Normal", None)

