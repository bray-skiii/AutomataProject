"""
Application entry point for Flood Early Warning Station Moore Machine desktop simulator.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure flood_fsm package directory is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from flood_fsm.application.simulator import FloodSimulator
from flood_fsm.data.loader import DataValidationError, load_all_configs
from flood_fsm.presentation.main_window import MainWindow


def main() -> int:
    """Main execution function."""
    app = QApplication(sys.argv)
    app.setApplicationName("Flood Early Warning Station")
    app.setOrganizationName("Hydro-FloodWatch")

    # 1. Load configurations
    try:
        config = load_all_configs()
    except DataValidationError as exc:
        QMessageBox.critical(
            None,
            "Configuration Error",
            f"Failed to load and validate system configurations:\n\n{exc}",
        )
        return 1
    except Exception as exc:
        QMessageBox.critical(
            None,
            "Unexpected Error",
            f"An unexpected error occurred during startup:\n\n{exc}",
        )
        return 1

    # 2. Initialize pure application simulation engine
    simulator = FloodSimulator(config)

    # 3. Initialize presentation layer
    window = MainWindow(simulator, config)
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

