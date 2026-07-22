# mcp_custom/pipeline/__init__.py
"""
pipeline — the sequential stages the orchestrator coordinates.

  document_stage.py  Run file workers + interpret -> plans/context/hints.
  query_stage.py     Run DB sub-agents with the document context.
"""
from mcp_custom.pipeline.document_stage import DocumentStage, DocumentStageResult
from mcp_custom.pipeline.query_stage import QueryStage

__all__ = ["DocumentStage", "DocumentStageResult", "QueryStage"]