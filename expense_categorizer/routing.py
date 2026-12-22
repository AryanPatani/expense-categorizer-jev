"""Confidence routing: decide whether a prediction is trusted or goes to manual review."""
from __future__ import annotations

from typing import Literal

RoutingStatus = Literal["auto", "needs_review"]


def route(confidence: float, threshold: float) -> RoutingStatus:
    """Same rule as the original code: confidence >= threshold is accepted automatically."""
    return "auto" if confidence >= threshold else "needs_review"
