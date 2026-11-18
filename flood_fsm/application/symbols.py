"""
Discrete symbol generation and input validation for the Flood Early Warning Station.
Converts raw river level readings into Moore machine input symbols (Sigma).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple
from flood_fsm.data.loader import ThresholdsConfig


class InputValidationError(ValueError):
    """Raised when water-level sensor input is invalid."""
    pass


@dataclass(frozen=True)
class SymbolClassification:
    symbol: str
    character: str
    rate: Optional[float]
    description: str


class SymbolGenerator:
    """Generates discrete symbols from continuous river water-level readings."""

    def __init__(self, thresholds: ThresholdsConfig):
        self.thresholds = thresholds

    def validate_reading(self, reading: float) -> float:
        """
        Validate that reading is a valid float, non-negative, and within configured limits.
        """
        if not isinstance(reading, (int, float)):
            raise InputValidationError(f"Water level must be numeric, got: {type(reading).__name__}")
        
        val = float(reading)
        if val < self.thresholds.min_level:
            raise InputValidationError(
                f"Reading {val:.2f} m is negative (minimum allowed: {self.thresholds.min_level:.1f} m)."
            )
        if val > self.thresholds.max_level:
            raise InputValidationError(
                f"Reading {val:.2f} m exceeds upper bound limit of {self.thresholds.max_level:.1f} m."
            )
        return val

    def classify_reading(
        self, current_level: float, previous_level: Optional[float]
    ) -> SymbolClassification:
        """
        Convert current and previous river levels into a single discrete Moore machine symbol.
        Enforces strict priority: L3 > R > L2 > L1, and L0 vs D below 15m.
        """
        h = self.validate_reading(current_level)
        t = self.thresholds

        # First reading special rule: no previous value
        if previous_level is None:
            if h < t.prep:
                sym = t.first_reading_rule.get("below_prep_symbol", "D")
                desc = f"First reading ({h:.1f}m < {t.prep:.1f}m): Initial steady monitoring"
            elif h >= t.forced:
                sym = "L3"
                desc = f"First reading ({h:.1f}m >= {t.forced:.1f}m): Forced evacuation level"
            elif h >= t.critical:
                sym = "L2"
                desc = f"First reading ({t.critical:.1f}m <= {h:.1f}m < {t.forced:.1f}m): Critical range"
            else:  # t.prep <= h < t.critical
                sym = "L1"
                desc = f"First reading ({t.prep:.1f}m <= {h:.1f}m < {t.critical:.1f}m): Preparation range"
            
            char = t.symbol_to_character.get(sym, sym)
            return SymbolClassification(symbol=sym, character=char, rate=None, description=desc)

        prev = self.validate_reading(previous_level)
        rate = round(h - prev, 4)

        # Overlap priority: L3 > R > L2 > L1
        if h >= t.forced:
            sym = "L3"
            desc = f"Level {h:.1f}m >= {t.forced:.1f}m: Forced evacuation level"
        elif (t.prep <= h < t.forced) and (rate >= t.rapid_rise_min):
            sym = "R"
            desc = f"Level {h:.1f}m with rapid rise rate {rate:+.1f} m/min (>= {t.rapid_rise_min:.1f} m/min)"
        elif t.critical <= h < t.forced:
            sym = "L2"
            desc = f"Level {h:.1f}m in critical range [{t.critical:.1f}m, {t.forced:.1f}m)"
        elif t.prep <= h < t.critical:
            sym = "L1"
            desc = f"Level {h:.1f}m in preparation range [{t.prep:.1f}m, {t.critical:.1f}m)"
        else:
            # h < t.prep (below 15 m)
            if h > prev:
                sym = "L0"
                desc = f"Level {h:.1f}m below {t.prep:.1f}m, rising (rate {rate:+.1f} m/min)"
            else:
                sym = "D"
                desc = f"Level {h:.1f}m below {t.prep:.1f}m, steady or falling (rate {rate:+.1f} m/min)"

        char = t.symbol_to_character.get(sym, sym)
        return SymbolClassification(symbol=sym, character=char, rate=rate, description=desc)

    def get_timer_symbol(self) -> SymbolClassification:
        """Return the automatic 30-second timer expiration symbol T."""
        char = self.thresholds.symbol_to_character.get("T", "t")
        return SymbolClassification(
            symbol="T",
            character=char,
            rate=None,
            description="30-second timer expired (automatic event)",
        )

    def symbol_for_injected_char(self, char_or_sym: str) -> SymbolClassification:
        """Map injected character or symbol name to a SymbolClassification."""
        token = char_or_sym.strip()
        if token in self.thresholds.character_to_symbol:
            sym = self.thresholds.character_to_symbol[token]
            char = token
        elif token in self.thresholds.symbol_to_character:
            sym = token
            char = self.thresholds.symbol_to_character[token]
        else:
            raise InputValidationError(f"Unknown input symbol or character: '{char_or_sym}'")

        return SymbolClassification(
            symbol=sym,
            character=char,
            rate=None,
            description=f"Directly injected symbol {sym} ('{char}')",
        )

