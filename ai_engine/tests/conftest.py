"""Make the repo root importable so tests run from the repository root."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from ai_engine import RecommendationEngine  # noqa: E402
from ai_engine.tests.factories import TODAY  # noqa: E402


@pytest.fixture
def engine():
    return RecommendationEngine(today=TODAY)
