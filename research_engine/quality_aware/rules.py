"""Explicit rules that turn quality indicators into decisions.

A rule holds if all of its conditions hold. There is no scoring and no learning: every decision
can be repeated by hand from the values that are stored with it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from ..quality_assessment import FEATURES


@dataclass(frozen=True)
class Condition:
    """An indicator that must exceed a limit."""

    feature: str
    above: float


@dataclass(frozen=True)
class Rule:
    """What is looked for, how it is recognised and what follows."""

    id: str
    #: What the rule is taken to have found, in words.
    finding: str
    conditions: tuple[Condition, ...]
    #: Identifier of the processing step. ``None`` only reports the finding.
    action: str | None
    #: What the action does, or what is recommended instead of it.
    consequence: str
    #: ``withhold`` rules stop all processing of the segment.
    kind: Literal["process", "withhold"] = "process"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "finding": self.finding, "action": self.action,
            "consequence": self.consequence, "kind": self.kind,
            "conditions": [{"feature": item.feature, "name": FEATURES[item.feature].name,
                            "unit": FEATURES[item.feature].unit, "above": item.above}
                           for item in self.conditions],
        }


@dataclass(frozen=True)
class Decision:
    """The outcome for one segment, with the reason for every part of it."""

    #: Rules whose conditions hold.
    findings: tuple[str, ...]
    #: Rules that need an indicator which is unavailable here.
    undecided: tuple[str, ...]
    #: Processing steps to apply, in the order of the rules.
    actions: tuple[str, ...]
    reasons: tuple[str, ...]


def _number(value: float) -> str:
    return f"{value:.4g}"


def _evidence(rule: Rule, values: Mapping[str, float | None]) -> str:
    parts = []
    for item in rule.conditions:
        spec, value = FEATURES[item.feature], values[item.feature]
        assert value is not None
        unit = f" {spec.unit}" if spec.unit and spec.unit != "signal" else ""
        # Only the first letter, so that "QRS" and "Hz" keep their form.
        name = spec.name[0].lower() + spec.name[1:] if spec.name[1:2].islower() else spec.name
        parts.append(f"{name} {_number(value)}{unit} > {_number(item.above)}{unit}")
    return " and ".join(parts)


def decide(values: Mapping[str, float | None], rules: Sequence[Rule]) -> Decision:
    """Apply every rule to the indicators of one segment."""
    findings, undecided, actions, reasons = [], [], [], []
    withheld = False
    for rule in rules:
        measured = [values[item.feature] for item in rule.conditions]
        holds = [None if value is None else value > item.above
                 for value, item in zip(measured, rule.conditions, strict=True)]
        if False in holds:
            continue
        if None in holds:
            undecided.append(rule.id)
            missing = [FEATURES[item.feature].name
                       for item, value in zip(rule.conditions, measured, strict=True)
                       if value is None]
            reasons.append(f"{rule.finding}: not decided, because the indicator "
                           f"\"{missing[0]}\" is unavailable. Nothing is done.")
            continue
        findings.append(rule.id)
        evidence = f"{rule.finding} ({_evidence(rule, values)})"
        if rule.kind == "withhold":
            withheld = True
            reasons.append(f"{evidence}: {rule.consequence}")
        elif withheld and rule.action is not None:
            reasons.append(f"{evidence}: not processed, because the segment is withheld.")
        else:
            reasons.append(f"{evidence}: {rule.consequence}")
            if rule.action is not None:
                actions.append(rule.action)
    if not findings and not undecided:
        reasons.append("No limit is exceeded, so the segment is left as it is.")
    return Decision(tuple(findings), tuple(undecided), tuple(actions), tuple(reasons))
