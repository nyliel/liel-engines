"""Structured data models for Liel Discovery Engine v2.0.0."""

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Finding:
    """Actionable, evidenced finding emitted by an LDE module."""

    path: str
    rule: str
    priority: int
    dimension: str
    module: str
    evidence: str
    summary: str
    observed: str
    expected: str
    reason: str
    fix: str
    verify: str
    lreSubstantiated: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        extra = data.pop("extra", {})
        data.update(extra)
        return data
