"""Pure domain layer: no Qt, database, AI or network imports allowed here."""

from .aggregation import aggregate
from .engine import ENGINE_VERSION, analyze_report_limits
from .evaluation import evaluate_report_limits
from .quantities import Dimension, Quantity, QuantityError, parse_decimal

__all__ = [
    "ENGINE_VERSION",
    "Dimension",
    "Quantity",
    "QuantityError",
    "aggregate",
    "analyze_report_limits",
    "evaluate_report_limits",
    "parse_decimal",
]
