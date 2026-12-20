"""evalgate: block a prompt or model change unless it clears accuracy, safety and cost gates."""

from evalgate.fixtures import Fixture, load_fixtures
from evalgate.gate import Gates, Report, Result, run
from evalgate.scorer import Scored, Scorer

__all__ = [
    "Fixture",
    "Gates",
    "Report",
    "Result",
    "Scored",
    "Scorer",
    "load_fixtures",
    "run",
]
