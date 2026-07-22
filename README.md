# Multi-Capability MCP Agent System — Architecture Overview

## What It Does (one line)
Takes a user prompt (+ optional file), intelligently routes it to the right capabilities — **databases** (via MCP) and/or **document parsers** (OCR/PDF) — and returns one synthesized, analyzed answer.

---

## Top-Level Structure

```
mcp_prototype/
├── README.md            # project docs
├── pyproject.toml       # dependencies & project metadata
├── uv.lock              # locked dependency versions
├── mcp_custom/          # THE CORE LIBRARY (the agent system)
├── utils/               # shared helpers (config loading, etc.)
├── resources/           # config files, sample docs, static assets
├── runnable/            # entry-point / manual run scripts
├── play.py, t.py        # scratch/experimentation files (⚠ candidates for cleanup)
```

---

## `mcp_custom/` — The Agent System

```
mcp_custom/
├── __init__.py          # public exports
├── orchestrator.py      # top-level coordinator (facade + singleton)
├── core/                # foundational building blocks
├── agents/              # the "thinkers" (LLM + deterministic)
├── routing/             # decides WHICH capabilities to use
├── pipeline/            # the sequential stages of a request
├── server/              # the MCP database server (Postgres tools)
└── tests/               # verbose isolation & integration tests
```

---

## Module Breakdown

### `mcp_custom/core/` — Foundational Building Blocks
- `models.py` → `LookupPlan`, `AskResult` — typed data contracts passed between components
- `pool.py` → `MCPConnection` (DB transport), `HTTPWorker` (OCR/PDF transport), `CapabilityPool` (builds & manages both)

### `mcp_custom/agents/` — The Agents
- `base.py` → `BaseAgent` — enforces config-injection (every agent has `config` + `client`)
- `router.py` → `Router` — LLM decides which capabilities are relevant
- `subagent.py` → `SubAgent` — LLM tool-calling loop scoped to ONE database
- `interpreter.py` → `Interpreter` — raw parser output → structured `LookupPlan` (cheap triage)
- `synthesizer.py` → `Synthesizer` — analyzes/merges all results → final answer
- `runners.py` → `WorkerRunner` — deterministic wrapper for OCR/PDF services (no LLM)

### `mcp_custom/routing/` — Routing Decisions
- `file_detector.py` → `FileDetector` — file path → `pdf` / `image` / `none` (deterministic)
- `routing_policy.py` → `RoutingPolicy` — LLM routing + deterministic enforcement rules **(the extension point for custom routing logic)**

### `mcp_custom/pipeline/` — Execution Stages
- `document_stage.py` → `DocumentStage` — run OCR/PDF workers → interpret → context + hints
- `query_stage.py` → `QueryStage` — run DB sub-agents (parallel) with injected context

### `mcp_custom/server/` — MCP Database Server
- The Postgres MCP server exposing DB tools (`pg_query`, `pg_explore`, `pg_order_info`, etc.)
- Runs standalone over HTTP; the library connects *to* it as a client

### `mcp_custom/orchestrator.py` — Coordinator
- `_Orchestrator` — singleton; owns config, client, pool, agents, and pipeline stages
- `Orchestrator` — public facade (`ask()`, `shutdown()`)

### `utils/` — Shared Helpers
- `config_loader.py` → `Config`, `MCPDatabase`, `HTTPWorkerCfg` — loads & validates `config.yaml`; the single settings object injected everywhere

---

## Request Flow (high level)

```
prompt + optional file
        │
        ▼
FileDetector      → file_kind (pdf / image / none)
RoutingPolicy     → which capabilities? (LLM choice + deterministic rules)
DocumentStage     → parse file (OCR/PDF) → interpret → LookupPlan + context
QueryStage        → query chosen DB(s) via SubAgent + MCP tools (parallel)
Synthesizer       → analyze everything → ONE coherent answer
        │
        ▼
AskResult { answer, routed_to, plans, per_capability }
```

---

## Key Design Principles

- **Config injection** — one `Config` from `config.yaml`, passed into every class (no globals)
- **Capability `kind` discriminator** — `mcp_db` → LLM sub-agent; `http_worker` → deterministic call
- **Two-tier routing** — coarse (which DB, by `Router`) + fine (which tables, by `SubAgent` tools)
- **Stage separation** — routing / document / query each isolated, testable, extensible
- **Facade + singleton** — `Orchestrator` is the only public entry; state lives in `_Orchestrator`
- **Uniform output contract** — every capability returns a string; the `Synthesizer` reconciles them

---

## Where to Extend

| Want to add... | Edit... |
|---|---|
| A new database | `config.yaml` (one entry) |
| A new OCR/PDF-style service | `config.yaml` (+ `core/pool.py` if new transport) |
| New routing behavior | `routing/routing_policy.py` → `_enforce` |
| A new document interpreter prompt | `agents/interpreter.py` / prompts |
| A new pipeline step | `pipeline/` (new stage) + wire into `orchestrator.py` |

---

## Cleanup Notes (housekeeping)

- ⚠️ `play.py`, `t.py` — scratch files; move to a `scratch/` dir or delete
- ⚠️ `__pycache__/` — add to `.gitignore`
- ✅ Tests consolidated under `mcp_custom/tests/`
- ✅ `runnable/` holds manual entry scripts (keep entry points out of the library core)

---

Want me to turn this into a polished `README.md` with a diagram, install steps, and a "run your first query" example?



-----------------------

# RUNTIME GRAPH

# Runtime Walkthrough — Following a Prompt Through the System

This document traces a **single request** end-to-end, showing exactly which class in which file handles it at each step.

---

## The Example Request

```python
result = await Orchestrator.ask(
    config,
    prompt="Is the person in this ID card registered in our orders? What's their policy status?",
    file_path="id_card.jpg",
)
```

**Scenario:** A user uploads a photo of an ID card and asks whether that person exists in the order database and what their policy status is. This exercises **the full pipeline** — OCR parsing, interpretation, DB routing, querying, and synthesis.

---

## Step-by-Step Trace

### Step 0 — Config is born
**File:** `utils/config_loader.py` · **Class:** `Config`
```python
config = Config.from_yaml("config.yaml")
```
- Reads YAML, validates it into typed models (`MCPDatabase`, `HTTPWorkerCfg`).
- This single `config` object is **injected** into everything downstream.

---

### Step 1 — Enter the facade
**File:** `mcp_custom/orchestrator.py` · **Class:** `Orchestrator` (facade)
```python
Orchestrator.ask(config, prompt, file_path)
  → _Orchestrator.get(config)   # build-or-reuse singleton
  → inst.ask(prompt, file_path) # delegate to the real coordinator
```
- The facade's only job: fetch the singleton `_Orchestrator` and delegate.

---

### Step 2 — Singleton startup (first call only)
**File:** `mcp_custom/orchestrator.py` · **Class:** `_Orchestrator`
- On first call, `__init__` wires up all components (all config-injected):
  - `CapabilityPool(config)` — the transport layer
  - `Router`, `Interpreter`, `Synthesizer` — the agents
  - `RoutingPolicy`, `DocumentStage`, `QueryStage` — the pipeline
- `_startup()` → `pool.connect_all()`:
  - **File:** `mcp_custom/core/pool.py` · **Class:** `CapabilityPool`
  - `db1` → creates an `MCPConnection`, connects over HTTP, lists tools
  - `ocr`, `pdf` → creates `HTTPWorker` objects (no connection needed)

---

### Step 3 — Detect the file type
**File:** `mcp_custom/routing/file_detector.py` · **Class:** `FileDetector`
```python
FileDetector.detect("id_card.jpg")  → "image"
```
- Deterministic: `.jpg` → `"image"`. No LLM involved.

---

### Step 4 — Decide which capabilities to use
**File:** `mcp_custom/routing/routing_policy.py` · **Class:** `RoutingPolicy`
```python
targets = await routing.decide(prompt, file_kind="image")
```
Two sub-steps:

**4a — LLM routing**
**File:** `mcp_custom/agents/router.py` · **Class:** `Router`
- Sends prompt + capability descriptions to the cheap model (`config.models.router`).
- Returns e.g. `["ocr", "db1"]` — "parse the image, then look up in orders DB."

**4b — Deterministic enforcement** (`RoutingPolicy._enforce`)
- Rule: `image` → force the `ocr` worker (never `pdf`).
- Rule: file present → ensure a DB is routed for lookup.
- Result: `targets = ["ocr", "db1"]`

---

### Step 5 — Document stage (parse + interpret)
**File:** `mcp_custom/pipeline/document_stage.py` · **Class:** `DocumentStage`
```python
doc = await document_stage.run(targets, "id_card.jpg")
```

**5a — Run the OCR worker**
**File:** `mcp_custom/agents/runners.py` · **Class:** `WorkerRunner`
→ **File:** `mcp_custom/core/pool.py` · **Class:** `HTTPWorker`
- `call_file("id_card.jpg")` POSTs the image to the OCR service.
- Returns raw JSON: `{"National_ID":"5889688065","Full_Name":"...","Issuing_Place":"..."}`

**5b — Interpret the raw output**
**File:** `mcp_custom/agents/interpreter.py` · **Class:** `Interpreter`
→ produces **File:** `mcp_custom/core/models.py` · **Class:** `LookupPlan`
- Cheap LLM reads the OCR JSON, extracts clean lookup keys:
  ```
  extracted_fields: {national_id: "5889688065", full_name: "..."}
  suggested_tools:  ["pg_order_info"]
  lookup_intent:    "Find orders for national_id 5889688065 and report policy status"
  ```
- `DocumentStage` bundles this into `extra_context` + `pref_tools`/`pref_tables`.

---

### Step 6 — Query stage (database lookup)
**File:** `mcp_custom/pipeline/query_stage.py` · **Class:** `QueryStage`
```python
db_results = await query_stage.run(targets, prompt, doc.extra_context, ...)
```

**Per DB (here `db1`), runs a sub-agent:**
**File:** `mcp_custom/agents/subagent.py` · **Class:** `SubAgent`
- Capable LLM (`config.models.subagent`) receives the prompt + the interpreted context (national_id, lookup_intent).
- Enters a **tool-calling loop**:
  - Calls MCP tools via **File:** `core/pool.py` · **Class:** `MCPConnection.call_tool`
  - e.g. `pg_order_info(filters={"national_id": "5889688065"})`
  - Reads the result, decides if it needs another call, or answers.
- Returns a prose answer: *"Yes, found order #4471; policy status is active..."*

---

### Step 7 — Synthesize the final answer
**File:** `mcp_custom/agents/synthesizer.py` · **Class:** `Synthesizer`
```python
answer = await synth.synthesize(prompt, merged_results)
```
- Receives all gathered results (`db1` answer + `ocr_raw` + extracted fields).
- Capable LLM analyzes them against the original question and writes ONE coherent answer.

---

### Step 8 — Return typed result
**File:** `mcp_custom/core/models.py` · **Class:** `AskResult`
```python
return AskResult(
    answer="Yes, this person (National ID 5889688065) has order #4471; policy is active...",
    routed_to=["ocr", "db1"],
    plans={"ocr": LookupPlan(...)},
    per_capability={"db1": "...", "ocr_raw": "..."},
)
```

---

## Runtime Graph

```
                         ┌────────────────────────────┐
  user code              │  Config.from_yaml()          │  utils/config_loader.py
  ─────────►             │  → config (injected below)   │  Config
                         └──────────────┬───────────────┘
                                        │
                         ┌──────────────▼───────────────┐
                         │  Orchestrator.ask()  [facade] │  orchestrator.py
                         │  → _Orchestrator.get()        │  Orchestrator / _Orchestrator
                         └──────────────┬───────────────┘
                                        │  (startup once)
                         ┌──────────────▼───────────────┐
                         │  CapabilityPool.connect_all() │  core/pool.py
                         │   db1→MCPConnection            │  MCPConnection
                         │   ocr,pdf→HTTPWorker           │  HTTPWorker
                         └──────────────┬───────────────┘
                                        │
             ┌──────────────────────────┼──────────────────────────┐
             ▼                                                       │
  ┌────────────────────┐                                            │
  │ FileDetector.detect│  routing/file_detector.py                  │
  │  "id_card.jpg"→image│  FileDetector                             │
  └─────────┬──────────┘                                            │
            ▼                                                        │
  ┌────────────────────┐        ┌──────────────────────┐           │
  │ RoutingPolicy.decide│──────► │  Router.route()       │           │
  │  routing_policy.py  │        │  agents/router.py     │           │
  │  RoutingPolicy      │◄────── │  → ["ocr","db1"]      │           │
  │  (_enforce rules)   │        └──────────────────────┘           │
  └─────────┬──────────┘                                            │
            ▼   targets = ["ocr","db1"]                             │
  ┌─────────────────────────────────────────────┐                  │
  │ DocumentStage.run()   pipeline/document_stage.py                │
  │   ┌──────────────┐   ┌─────────────────────┐ │                  │
  │   │ WorkerRunner ├──►│ HTTPWorker.call_file │ │  OCR service     │
  │   │ runners.py   │   │ core/pool.py         │ │  (HTTP)          │
  │   └──────────────┘   └─────────┬───────────┘ │                  │
  │                                ▼ raw JSON     │                  │
  │   ┌──────────────────────────────────────┐   │                  │
  │   │ Interpreter.interpret()               │   │                  │
  │   │ agents/interpreter.py → LookupPlan    │   │  core/models.py  │
  │   └──────────────────────────────────────┘   │                  │
  └───────────────────┬─────────────────────────┘                  │
                      │  extra_context + hints                       │
                      ▼                                              │
  ┌─────────────────────────────────────────────┐                  │
  │ QueryStage.run()      pipeline/query_stage.py │                  │
  │   ┌─────────────────────────────────────┐    │                  │
  │   │ SubAgent.run()  agents/subagent.py   │    │                  │
  │   │   loop:                              │    │                  │
  │   │   MCPConnection.call_tool()          ├───►│  MCP DB server   │
  │   │   core/pool.py                       │◄───┤  (HTTP, db1)     │
  │   │   e.g. pg_order_info(national_id=…)  │    │                  │
  │   └─────────────────────────────────────┘    │                  │
  └───────────────────┬─────────────────────────┘                  │
                      │  db answers + ocr raw                        │
                      ▼                                              │
  ┌─────────────────────────────────────────────┐                  │
  │ Synthesizer.synthesize()  agents/synthesizer.py                 │
  │  → analyzes all results → ONE answer          │                 │
  └───────────────────┬─────────────────────────┘                  │
                      ▼                                              │
  ┌─────────────────────────────────────────────┐                  │
  │ AskResult   core/models.py                    │ ◄────────────────┘
  │  {answer, routed_to, plans, per_capability}   │
  └─────────────────────────────────────────────┘
```

---

## Class Responsibility Summary (in call order)

| # | Class | File | Job |
|---|---|---|---|
| 0 | `Config` | `utils/config_loader.py` | Load + validate settings; injected everywhere |
| 1 | `Orchestrator` | `orchestrator.py` | Public facade → delegate to singleton |
| 2 | `_Orchestrator` | `orchestrator.py` | Wire components; coordinate stages |
| 2 | `CapabilityPool` | `core/pool.py` | Build/connect DB + worker transports |
| 3 | `FileDetector` | `routing/file_detector.py` | file path → file_kind |
| 4 | `RoutingPolicy` | `routing/routing_policy.py` | Final capability set (LLM + rules) |
| 4 | `Router` | `agents/router.py` | LLM picks relevant capabilities |
| 5 | `DocumentStage` | `pipeline/document_stage.py` | Parse + interpret documents |
| 5 | `WorkerRunner`→`HTTPWorker` | `agents/runners.py`, `core/pool.py` | Call OCR/PDF service |
| 5 | `Interpreter` | `agents/interpreter.py` | Raw output → `LookupPlan` |
| 6 | `QueryStage` | `pipeline/query_stage.py` | Run DB sub-agents |
| 6 | `SubAgent`→`MCPConnection` | `agents/subagent.py`, `core/pool.py` | LLM tool loop → DB tools |
| 7 | `Synthesizer` | `agents/synthesizer.py` | Analyze all → final answer |
| 8 | `AskResult` | `core/models.py` | Typed response |

---

## Two Decision Points, Two Mechanisms

The trace highlights the system's central design idea — **two kinds of decisions:**

| Decision | Where | How |
|---|---|---|
| Which **file worker**? | `FileDetector` + `RoutingPolicy._enforce` | **Deterministic** (extension → worker) |
| Which **database(s)**? | `Router` (LLM) | **Semantic** (question vs. DB descriptions) |
| Which **tables/tools** inside a DB? | `SubAgent` (LLM + MCP tools) | **Fine-grained**, delegated to the DB's own tools |

---

Want me to add a **failure-path version** of this graph (what happens when OCR errors, a DB is unreachable, or the router picks no DB) so the docs also cover degraded behavior?