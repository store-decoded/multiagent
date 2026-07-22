# mcp_custom/agents/__init__.py
"""
============================================================================
 mcp_custom.agents  —  Agent layer of the multi-capability MCP system
============================================================================

This package contains all the LLM-driven and deterministic "agents" that the
Orchestrator coordinates. Each agent follows the project-wide CONFIG-INJECTION
pattern: it receives a shared `Config` (+ OpenAI client) and stores them.

Modules
-------
  base.py         BaseAgent — shared config/client injection foundation.
  router.py       Router — CAPABILITY ROUTER. Decides which capabilities
                  (databases/workers) handle a request. Extension point for
                  adding new custom routing logic.
  subagent.py     SubAgent — LLM tool-calling loop scoped to ONE MCP database.
  interpreter.py  Interpreter — turns raw parser output into a LookupPlan
                  (pure triage, cheap model).
  synthesizer.py  Synthesizer — merges per-capability results into one answer.
  runners.py      WorkerRunner/OCRRunner — deterministic wrappers over HTTP
                  workers (OCR/PDF), no LLM.

Related
-------
  ../prompts/interpreter_prompts.py   System prompts (kept out of logic).
  ../models.py                        LookupPlan dataclass (agent I/O contract).
  ../pool.py                          MCPConnection / HTTPWorker transports.

Scalability
-----------
  * Add a new document source  -> add a prompt in prompts/interpreter_prompts.py.
  * Add new routing behavior    -> subclass/extend Router in router.py.
  * Add a new deterministic svc -> add a WorkerRunner usage; worker in pool.py.
============================================================================
"""
from mcp_custom.agents.base import BaseAgent
from mcp_custom.agents.router import Router
from mcp_custom.agents.subagent import SubAgent
from mcp_custom.agents.interpreter import Interpreter
from mcp_custom.agents.synthesizer import Synthesizer
from mcp_custom.agents.runners import WorkerRunner, OCRRunner

__all__ = [
    "BaseAgent",
    "Router",
    "SubAgent",
    "Interpreter",
    "Synthesizer",
    "WorkerRunner",
    "OCRRunner",
]# mcp_custom/agents/__init__.py
"""
============================================================================
 mcp_custom.agents  —  Agent layer of the multi-capability MCP system
============================================================================

This package contains all the LLM-driven and deterministic "agents" that the
Orchestrator coordinates. Each agent follows the project-wide CONFIG-INJECTION
pattern: it receives a shared `Config` (+ OpenAI client) and stores them.

Modules
-------
  base.py         BaseAgent — shared config/client injection foundation.
  router.py       Router — CAPABILITY ROUTER. Decides which capabilities
                  (databases/workers) handle a request. Extension point for
                  adding new custom routing logic.
  subagent.py     SubAgent — LLM tool-calling loop scoped to ONE MCP database.
  interpreter.py  Interpreter — turns raw parser output into a LookupPlan
                  (pure triage, cheap model).
  synthesizer.py  Synthesizer — merges per-capability results into one answer.
  runners.py      WorkerRunner/OCRRunner — deterministic wrappers over HTTP
                  workers (OCR/PDF), no LLM.

Related
-------
  ../prompts/interpreter_prompts.py   System prompts (kept out of logic).
  ../models.py                        LookupPlan dataclass (agent I/O contract).
  ../pool.py                          MCPConnection / HTTPWorker transports.

Scalability
-----------
  * Add a new document source  -> add a prompt in prompts/interpreter_prompts.py.
  * Add new routing behavior    -> subclass/extend Router in router.py.
  * Add a new deterministic svc -> add a WorkerRunner usage; worker in pool.py.
============================================================================
"""
from mcp_custom.agents.base import BaseAgent
from mcp_custom.agents.router import Router
from mcp_custom.agents.subagent import SubAgent
from mcp_custom.agents.interpreter import Interpreter
from mcp_custom.agents.synthesizer import Synthesizer
from mcp_custom.agents.runners import WorkerRunner, OCRRunner

__all__ = [
    "BaseAgent",
    "Router",
    "SubAgent",
    "Interpreter",
    "Synthesizer",
    "WorkerRunner",
    "OCRRunner",
]