"""make the release_tester packages importable the same way the scripts import them"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
