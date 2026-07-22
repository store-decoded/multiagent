# mcp_custom/routing/__init__.py
"""
routing — capability routing layer.

  file_detector.py  file path -> file_kind (deterministic).
  routing_policy.py RoutingPolicy: LLM routing + deterministic rules.
                    Extend `_enforce` to add custom routing behavior.
"""
from mcp_custom.routing.file_detector import FileDetector
from mcp_custom.routing.routing_policy import RoutingPolicy

__all__ = ["FileDetector", "RoutingPolicy"]