"""
Timing constants and configuration for the Flood Early Warning Station UI.
"""

# Minimum duration (in milliseconds) the emergency siren remains active if not tied to announcement
SIREN_DURATION_MS: int = 10000

# Minimum duration (in milliseconds) the recorded voice announcement plays when audio is muted or fallback
ANNOUNCE_DURATION_MS: int = 10000
