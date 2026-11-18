"""
Root entry point forwarding to flood_fsm.main.
Allows running 'python main.py' from project workspace root.
"""

import sys
from flood_fsm.main import main

if __name__ == "__main__":
    sys.exit(main())

