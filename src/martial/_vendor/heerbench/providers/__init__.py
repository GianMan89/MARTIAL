"""Only the upstream request value object; MARTIAL supplies its own transport.

Extracted unchanged from HEERBench providers/base.py (MIT).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class GenerationRequest:
    request_id: str
    model: str
    system: str
    prefix: str
    task: str
    max_output_tokens: int = 2048
    temperature: float | None = None
    top_p: float | None = None
    seed: int | None = None
    parameters: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
