# models.py
"""
============================================================================
 models.py  —  Runtime data contracts exchanged BETWEEN agents/components
============================================================================

These are the typed payloads that flow through the system at RUNTIME
(document interpretation results, routing decisions, per-capability results).

NOTE: Configuration models (Config, MCPDatabase, HTTPWorkerCfg, ...) live in
`config_loader.py` and must be IMPORTED from there — never redefined here.

Contracts defined here
----------------------
  LookupPlan         Interpreter output -> DB sub-agent input.
  RoutingDecision    Router output (capabilities + reason).      [forward-looking]
  CapabilityResult   One capability's result inside an AskResult.[forward-looking]
  AskResult          The orchestrator's final response object.   [forward-looking]
============================================================================
"""
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# LookupPlan — Interpreter -> SubAgent contract (ACTIVE)
# ---------------------------------------------------------------------------
class LookupPlan(BaseModel):
    """Structured distillation of raw parser output, used to guide the DB
    sub-agent toward an efficient lookup."""
    document_type: str = "unknown"
    extracted_fields: dict[str, Any] = Field(default_factory=dict)
    suggested_tables: list[str] = Field(default_factory=list)
    suggested_tools: list[str] = Field(default_factory=list)
    lookup_intent: str = ""
    confidence: float = 0.0
    notes: str = ""

    @classmethod
    def from_json(cls, data: dict) -> "LookupPlan":
        """Lenient constructor from a possibly-incomplete LLM JSON object.
        Missing keys fall back to defaults; wrong types are coerced/ignored."""
        return cls(
            document_type=data.get("document_type", "unknown"),
            extracted_fields=data.get("extracted_fields") or {},
            suggested_tables=data.get("suggested_tables") or [],
            suggested_tools=data.get("suggested_tools") or [],
            lookup_intent=data.get("lookup_intent", ""),
            confidence=_safe_float(data.get("confidence")),
            notes=data.get("notes", ""),
        )


# ---------------------------------------------------------------------------
# RoutingDecision — Router output (FORWARD-LOOKING; optional to adopt)
# ---------------------------------------------------------------------------
class RoutingDecision(BaseModel):
    """What the Router decided: which capabilities to use and why."""
    capabilities: list[str] = Field(default_factory=list)
    reason: str = ""

    @classmethod
    def from_json(cls, data: dict) -> "RoutingDecision":
        return cls(
            capabilities=data.get("capabilities") or [],
            reason=data.get("reason", ""),
        )


# ---------------------------------------------------------------------------
# CapabilityResult / AskResult — Orchestrator output (FORWARD-LOOKING)
# ---------------------------------------------------------------------------
class CapabilityResult(BaseModel):
    """The output produced by a single capability during an ask()."""
    name: str
    kind: str                      # "mcp_db" | "http_worker"
    output: str
    error: str | None = None


class AskResult(BaseModel):
    """The orchestrator's final structured response."""
    answer: str
    routed_to: list[str] = Field(default_factory=list)
    plans: dict[str, LookupPlan] = Field(default_factory=dict)
    per_capability: dict[str, str] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


