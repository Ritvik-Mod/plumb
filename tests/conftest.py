import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))  # lets tests import shared fixtures (alpha_fixtures)

import os

os.environ.setdefault("PLUMB_TODAY", "2026-12-05")  # schedule math is pinned to the data's "today"
