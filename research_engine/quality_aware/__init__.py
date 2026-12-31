"""Processing that is chosen segment by segment from measured signal quality."""

from .rules import Condition, Decision, Rule, decide
from .segments import Segmentation, segment_signal
from .strategy import QualityAwareStrategy

__all__ = [
    "Condition", "Decision", "QualityAwareStrategy", "Rule", "Segmentation", "decide",
    "segment_signal",
]
