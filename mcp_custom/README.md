# Multi-Capability MCP Agent System — Architecture Overview

## What It Does (one line)
Routes a user prompt (+ optional file) to the right capabilities — **databases** (via MCP) and/or **document parsers** (OCR/PDF) — then synthesizes one coherent answer.

---

## Project Structure

```
project/
├── config.yaml                  # ALL settings + secrets (URLs, models, capabilities)
├── main.py                      # CLI entry point (--config, --prompt, --file)
├── mcp_server.py                # The MCP database server (Postgres tools)
│
├── utils/
│   └── config_loader.py         # loads & validates config.yaml
│
└── mcp_custom/                  # the agent system
    ├── models.py                # runtime data contracts
    ├── pool.py                  # transport layer (connections)
    ├── orchestrator.py          # top-level coordinator
    ├── orchestrator_test.py     # verbose isolation tests
    │
    ├── agents/                  # the "thinkers" (LLM + deterministic)
    ├── routing/                 # decides WHICH capabilities to use
    ├── pipeline/                # the sequential stages of ask()
    └── prompts/                 # system prompts (kept out of logic)
```

---

## Directory & File Breakdown

### `utils/config_loader.py` — Configuration
- `Config` — the single shared settings object (injected everywhere)
- `MCPDatabase`, `HTTPWorkerCfg` — typed capability models (URL computed from host/port)
- `OpenAISettings`, `ModelSettings`, `LimitSettings` — sub-sections
- **Pattern:** `Config.from_yaml(path)` → one object flows into every class

### `mcp_custom/models.py` — Data Contracts
- `LookupPlan` — interpreter output → sub-agent input (extracted fields, suggested tables/tools)
- `AskResult` — orchestrator's final typed response
- `RoutingDecision`, `CapabilityResult` — forward-looking typed payloads

### `mcp_custom/pool.py` — Transport Layer
- `MCPConnection` — talks MCP protocol (HTTP) to one database; lists & calls tools
- `HTTPWorker` — talks plain HTTP to one deterministic service (OCR/PDF)
- `CapabilityPool` — builds the right object per capability `kind`; manages lifecycle

### `mcp_custom/agents/` — The Agents
- `base.py` → `BaseAgent` — enforces config-injection (every agent has `config` + `client`)
- `router.py` → `Router` — LLM picks which capabilities are relevant
- `subagent.py` → `SubAgent` — LLM tool-calling loop scoped to ONE database
- `interpreter.py` → `Interpreter` — raw parser output → `LookupPlan` (cheap triage)
- `synthesizer.py` → `Synthesizer` — merges/analyzes results → final answer
- `runners.py` → `WorkerRunner`/`OCRRunner` — deterministic wrappers (no LLM)
- `test.py` — verbose per-class isolation tests

### `mcp_custom/routing/` — Routing Decisions
- `file_detector.py` → `FileDetector` — file path → `"pdf"`/`"image"`/`"none"` (deterministic)
- `routing_policy.py` → `RoutingPolicy` — LLM route + deterministic enforcement rules **(extension point for custom routing)**

### `mcp_custom/pipeline/` — Execution Stages
- `document_stage.py` → `DocumentStage` — run workers + interpret → plans/context/hints
- `query_stage.py` → `QueryStage` — run DB sub-agents (parallel) with injected context

### `mcp_custom/prompts/` — Prompts
- `interpreter_prompts.py` — system prompts for prism/percept interpretation (versioned separately from logic)

### `mcp_custom/orchestrator.py` — Coordinator
- `_Orchestrator` — singleton; owns config, client, pool, agents, stages
- `Orchestrator` — public facade (`ask()`, `shutdown()`)

---

## The Flow (high level)

```
prompt + file
   │
   ▼
FileDetector      → file_kind (pdf/image/none)
RoutingPolicy     → which capabilities (LLM + rules)
DocumentStage     → parse file (OCR/PDF) → interpret → LookupPlan + context
QueryStage        → query chosen DB(s) via SubAgent + tools
Synthesizer       → analyze everything → ONE answer
   │
   ▼
AskResult { answer, routed_to, plans, per_capability }
```

---

## Key Design Principles

- **Config injection** — one `Config` from YAML, passed into every class (no globals)
- **Capability `kind` discriminator** — `mcp_db` → LLM sub-agent; `http_worker` → deterministic call
- **Two-tier routing** — coarse (which DB, by Router) + fine (which tables, by SubAgent's tools)
- **Stage separation** — routing / document / query each isolated, testable, extensible
- **Facade + singleton** — `Orchestrator` is the only public entry; state lives in `_Orchestrator`
- **Uniform output contract** — every capability returns a string; synthesizer reconciles

---

## Where to Extend

| Want to add... | Edit... |
|---|---|
| A new database | `config.yaml` (one entry) |
| A new document service | `config.yaml` + `pool.py` (if new transport) |
| New routing behavior | `routing/routing_policy.py` → `_enforce` |
| A new document interpreter | `prompts/interpreter_prompts.py` |
| A new pipeline step | `pipeline/` (new stage) + wire in orchestrator |

Want me to turn this into a proper `README.md` with a diagram and setup/run instructions?