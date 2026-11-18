"""
Deterministic Moore Machine implementation M = (Q, Sigma, Delta, delta, lambda, q0).
Provides execution, step tracking, JFLAP string accumulation, and JFLAP XML export.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from flood_fsm.data.loader import MachineConfig, validate_machine_totality_and_determinism


class FSMExecutionError(RuntimeError):
    """Raised when an invalid state transition or operation occurs."""
    pass


@dataclass(frozen=True)
class TransitionResult:
    from_state: str
    symbol: str
    symbol_char: str
    to_state: str
    output: str
    output_changed: bool


class MooreMachine:
    """
    Formal Moore Machine engine.
    Output is strictly a function of current state: lambda: Q -> Delta.
    """

    def __init__(self, config: MachineConfig, symbol_to_char_map: Dict[str, str]):
        self.config = config
        self.symbol_to_char_map = symbol_to_char_map
        self.current_state = config.start_state
        self.step_count = 0
        self.input_symbols: List[str] = []
        self.jflap_chars: List[str] = []
        self.output_codes: List[str] = []

        # Validate on initialization
        self.verify_totality_and_determinism()

    def get_output_for_state(self, state: str) -> str:
        """Evaluate lambda(q)."""
        if state not in self.config.state_outputs:
            raise FSMExecutionError(f"No output assigned for state '{state}'")
        return self.config.state_outputs[state]

    @property
    def current_output(self) -> str:
        """Current output code lambda(q_curr)."""
        return self.get_output_for_state(self.current_state)

    def verify_totality_and_determinism(self) -> Tuple[bool, List[str]]:
        """Run totality and determinism check on the transition function delta."""
        return validate_machine_totality_and_determinism(
            states=self.config.states,
            alphabet=self.config.alphabet,
            transitions=self.config.transitions,
            outputs=self.config.outputs,
            state_outputs=self.config.state_outputs,
            start_state=self.config.start_state,
        )

    def step(self, symbol: str) -> TransitionResult:
        """
        Execute transition delta(current_state, symbol) -> next_state.
        Appends to symbol and output histories.
        """
        if symbol not in self.config.alphabet:
            raise FSMExecutionError(
                f"Symbol '{symbol}' is not in machine alphabet Sigma: {self.config.alphabet}"
            )

        from_state = self.current_state
        prev_output = self.current_output

        state_trans = self.config.transitions.get(from_state, {})
        if symbol not in state_trans:
            raise FSMExecutionError(
                f"Transition delta({from_state}, {symbol}) is undefined (non-total machine)."
            )

        next_state = state_trans[symbol]
        self.current_state = next_state
        next_output = self.get_output_for_state(next_state)

        char = self.symbol_to_char_map.get(symbol, symbol.lower()[:1])
        self.input_symbols.append(symbol)
        self.jflap_chars.append(char)
        self.output_codes.append(next_output)
        self.step_count += 1

        output_changed = (prev_output != next_output)

        return TransitionResult(
            from_state=from_state,
            symbol=symbol,
            symbol_char=char,
            to_state=next_state,
            output=next_output,
            output_changed=output_changed,
        )

    def reset(self) -> None:
        """Reset machine back to q0 (Normal) with empty history."""
        self.current_state = self.config.start_state
        self.step_count = 0
        self.input_symbols.clear()
        self.jflap_chars.clear()
        self.output_codes.clear()

    def get_input_string(self) -> str:
        """Return space-separated input symbol string (e.g. 'D L0 L1 R T...')."""
        return " ".join(self.input_symbols)

    def get_jflap_string(self) -> str:
        """Return accumulated JFLAP test string (e.g. 'sabrtbcdcbss')."""
        return "".join(self.jflap_chars)

    def get_output_string(self) -> str:
        """Return space-separated output codes string."""
        return " ".join(self.output_codes)

    def export_to_jflap_xml(self) -> str:
        """
        Export the Moore Machine to JFLAP 7/8 XML format (.jff).
        Structure:
          <structure>
            <type>moore</type>
            <automaton>
              <state id="..." name="...">
                <x>...</x><y>...</y>
                <initial/>
                <output>...</output>
              </state>
              <transition>
                <from>...</from>
                <to>...</to>
                <read>...</read>
                <transout/>
              </transition>
            </automaton>
          </structure>
        """
        # Node coordinates layout grouped like PDF page 6
        layout_positions = {
            "Normal": (150.0, 100.0),
            "Prep": (450.0, 100.0),
            "PrepClear": (750.0, 100.0),
            "Surge": (150.0, 300.0),
            "Evac": (450.0, 300.0),
            "Forced": (750.0, 300.0),
            "Clearing": (150.0, 500.0),
            "Silenced": (450.0, 500.0),
            "Recovery": (750.0, 500.0),
        }

        root = ET.Element("structure")
        type_elem = ET.SubElement(root, "type")
        type_elem.text = "moore"

        automaton = ET.SubElement(root, "automaton")
        automaton.append(ET.Comment(" The list of states. "))

        state_to_id: Dict[str, int] = {}
        for idx, state_name in enumerate(self.config.states):
            state_to_id[state_name] = idx
            state_elem = ET.SubElement(automaton, "state", id=str(idx), name=state_name)
            x_pos, y_pos = layout_positions.get(state_name, (100.0 + (idx % 3) * 250, 100.0 + (idx // 3) * 180))
            
            x_elem = ET.SubElement(state_elem, "x")
            x_elem.text = f"{x_pos:.1f}"
            y_elem = ET.SubElement(state_elem, "y")
            y_elem.text = f"{y_pos:.1f}"

            if state_name == self.config.start_state:
                ET.SubElement(state_elem, "initial")

            out_elem = ET.SubElement(state_elem, "output")
            out_elem.text = self.get_output_for_state(state_name)

        automaton.append(ET.Comment(" The list of transitions. "))

        # Write all 63 transitions explicitly
        for from_state, row in self.config.transitions.items():
            from_id = state_to_id[from_state]
            for sym, to_state in row.items():
                to_id = state_to_id[to_state]
                char = self.symbol_to_char_map.get(sym, sym.lower()[:1])
                trans_elem = ET.SubElement(automaton, "transition")
                from_e = ET.SubElement(trans_elem, "from")
                from_e.text = str(from_id)
                to_e = ET.SubElement(trans_elem, "to")
                to_e.text = str(to_id)
                read_e = ET.SubElement(trans_elem, "read")
                read_e.text = char
                transout_e = ET.SubElement(trans_elem, "transout")
                transout_e.text = ""

        xml_str = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
        return xml_str
