# mcp_custom/orchestrator_test.py
"""
============================================================================
 mcp_custom/orchestrator_test.py — Verbose tests for the orchestrator layer
============================================================================

Exercises the orchestrator AND each of its pipeline stages in isolation, so
you can verify the coordination logic and SEE every input/output. Follows the
config-injection pattern: one Config is loaded and passed everywhere.

USAGE
-----
    python -m mcp_custom.orchestrator_test --config config.yaml --only detector
    python -m mcp_custom.orchestrator_test --config config.yaml --only routing
    python -m mcp_custom.orchestrator_test --config config.yaml --file sam.pdf
    python -m mcp_custom.orchestrator_test --config config.yaml                # all

TESTS & DEPENDENCIES
--------------------
  detector      -> nothing (pure function)
  routing       -> OpenAI (Router)
  document      -> live HTTP worker + file + OpenAI (Interpreter)
  query         -> live MCP db + OpenAI (SubAgent)
  full          -> everything: orchestrator.ask() end-to-end
  lifecycle     -> connect/shutdown of the singleton

Ordered cheap -> expensive so you can isolate failures bottom-up.
============================================================================
"""
import json
import asyncio
import argparse
from utils.logger import logger
from openai import AsyncOpenAI

from utils.config_loader import Config
from mcp_custom.core.pool import CapabilityPool
from mcp_custom.agents import Router, Interpreter, Synthesizer
from mcp_custom.routing import FileDetector, RoutingPolicy
from mcp_custom.pipeline import DocumentStage, QueryStage
from mcp_custom.orchestrator import Orchestrator, _Orchestrator


# ---------------------------------------------------------------------------
# pretty printing helpers (same style as agents/test.py)
# ---------------------------------------------------------------------------
def banner(title: str):
    logger.debug("\n" + "=" * 70)
    logger.debug(f"  {title}")
    logger.debug("=" * 70)


def kv(label: str, value):
    logger.debug(f"  {label:22}: {value}")


def block(label: str, text: str, limit: int = 1500):
    logger.debug(f"\n  --- {label} ---")
    logger.debug(text[:limit])
    if len(text) > limit:
        logger.debug(f"  ... [truncated, total {len(text)} chars]")


def build_client(config: Config) -> AsyncOpenAI:
    return AsyncOpenAI(base_url=config.openai.base_url,
                       api_key=config.openai.api_key)


# ---------------------------------------------------------------------------
# 1) FileDetector — pure function, no deps
# ---------------------------------------------------------------------------
async def test_detector(config: Config, client, file_path):
    banner("TEST: FileDetector.detect()")
    cases = [None, "sam.pdf", "scan.jpg", "photo.PNG", "data.csv", file_path]
    for c in cases:
        kv(f"detect({c!r})", FileDetector.detect(c))


# ---------------------------------------------------------------------------
# 2) RoutingPolicy — Router (OpenAI) + deterministic enforcement
# ---------------------------------------------------------------------------
async def test_routing(config: Config, client, file_path):
    banner("TEST: RoutingPolicy.decide()  (LLM + enforcement rules)")

    # RoutingPolicy needs a pool (for kind()/names()); connect it lightly.
    pool = CapabilityPool(config)
    try:
        await pool.connect_all()
    except Exception as e:
        logger.debug(f"  (pool connect had issues, continuing: {e})")

    router = Router(config, client)
    policy = RoutingPolicy(config, router, pool)

    cases = [
        ("how many confirmed orders last month?", "none"),
        ("tell me the duration of this policy", "pdf"),
        ("extract the fields from this scan", "image"),
        ("does the policy in this pdf exist in our orders?", "pdf"),
    ]
    for prompt, fk in cases:
        kv("prompt", prompt)
        kv("file_kind", fk)
        targets = await policy.decide(prompt, fk)
        kv("-> decided", targets)
        logger.debug("-" * 50)

    await pool.close_all()


# ---------------------------------------------------------------------------
# 3) DocumentStage — workers + interpreter -> plans/context/hints
# ---------------------------------------------------------------------------
async def test_document(config: Config, client, file_path):
    banner("TEST: DocumentStage.run()  (live worker + interpreter)")
    if not file_path:
        logger.debug("  SKIPPED: pass --file <path> to test the document stage.")
        return

    file_kind = FileDetector.detect(file_path)
    cap_name = "pdf" if file_kind == "pdf" else "ocr"
    if cap_name not in config.capabilities:
        logger.debug(f"  SKIPPED: no capability '{cap_name}' in config.")
        return

    pool = CapabilityPool(config)
    await pool.connect_all()

    interpreter = Interpreter(config, client)
    stage = DocumentStage(config, pool, interpreter)

    kv("file", file_path)
    kv("targets", [cap_name])
    result = await stage.run([cap_name], file_path)

    for name, raw in result.worker_raw.items():
        block(f"raw output from '{name}'", raw, limit=1500)
    for name, plan in result.plans.items():
        kv(f"[{name}] document_type", plan.document_type)
        kv(f"[{name}] extracted_fields", plan.extracted_fields)
        kv(f"[{name}] suggested_tools", plan.suggested_tools)
        kv(f"[{name}] lookup_intent", plan.lookup_intent)
    kv("pref_tools", result.pref_tools)
    kv("pref_tables", result.pref_tables)
    block("extra_context (for db stage)", result.extra_context, limit=1500)

    await pool.close_all()


# ---------------------------------------------------------------------------
# 4) QueryStage — DB sub-agents with injected context
# ---------------------------------------------------------------------------
async def test_query(config: Config, client, file_path):
    banner("TEST: QueryStage.run()  (live MCP db)")

    db_name = next((n for n, c in config.capabilities.items()
                    if c.kind == "mcp_db"), None)
    if db_name is None:
        logger.debug("  SKIPPED: no mcp_db capability in config.")
        return

    pool = CapabilityPool(config)
    await pool.connect_all()
    if not pool.is_connected(db_name):
        logger.debug(f"  SKIPPED: db '{db_name}' not connected (server down?).")
        await pool.close_all()
        return

    stage = QueryStage(config, client, pool)

    kv("db capability", db_name)
    results = await stage.run(
        targets=[db_name],
        prompt="How many rows are in the biggest table?",
        extra_context='{"insurance_number": "INS-2024-99812"}',
        pref_tools={"pg_order_info"},
        pref_tables={"order_order"},
    )
    for name, out in results.items():
        block(f"db result '{name}'", out)

    await pool.close_all()


# ---------------------------------------------------------------------------
# 5) FULL — orchestrator.ask() end-to-end (through the facade)
# ---------------------------------------------------------------------------
async def test_full(config: Config, client, file_path):
    banner("TEST: Orchestrator.ask()  END-TO-END")

    prompt = ("tell me the duration of this policy" if file_path
              else "how many confirmed orders last month?")
    kv("prompt", prompt)
    kv("file", file_path)

    result = await Orchestrator.ask(config, prompt, file_path=file_path)

    kv("routed_to", result.routed_to)
    kv("per_capability keys", list(result.per_capability.keys()))
    for name, plan in result.plans.items():
        kv(f"plan[{name}].extracted", plan.extracted_fields)
    block("FINAL ANSWER", result.answer)

    # dump full structured result for inspection
    block("AskResult (json)",
          json.dumps(result.model_dump(), ensure_ascii=False, indent=2),
          limit=3000)

    await Orchestrator.shutdown()


# ---------------------------------------------------------------------------
# 6) LIFECYCLE — connect + shutdown of the singleton
# ---------------------------------------------------------------------------
async def test_lifecycle(config: Config, client, file_path):
    banner("TEST: singleton lifecycle (get / shutdown)")

    inst1 = await _Orchestrator.get(config)
    kv("instance 1", id(inst1))
    kv("ready", inst1._ready)
    kv("capabilities", inst1._pool.names())

    inst2 = await _Orchestrator.get(config)
    kv("instance 2", id(inst2))
    kv("same singleton?", inst1 is inst2)

    await Orchestrator.shutdown()
    kv("after shutdown, _instance", _Orchestrator._instance)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
TESTS = {
    "detector":  test_detector,
    "routing":   test_routing,
    "document":  test_document,
    "query":     test_query,
    "full":      test_full,
    "lifecycle": test_lifecycle,
}


async def main_async(args):
    config = Config.from_yaml(args.config)
    client = build_client(config)

    banner("SETUP")
    kv("config file", args.config)
    kv("router model", config.models.router)
    kv("subagent model", config.models.subagent)
    kv("capabilities", list(config.capabilities.keys()))
    kv("file", args.file)

    only = args.only
    order = ["detector", "routing", "document", "query", "lifecycle", "full"]
    for name in order:
        if only in (None, name):
            try:
                await TESTS[name](config, client, args.file)
            except Exception as e:
                banner(f"TEST '{name}' RAISED")
                logger.debug(f"  {type(e).__name__}: {e}")

    banner("DONE")


def main():
    p = argparse.ArgumentParser(description="Verbose orchestrator tests")
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--only", choices=list(TESTS.keys()), default=None)
    p.add_argument("--file", default=None,
                   help="image/PDF path for document/full tests")
    args = p.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()


"""
# pure function, no infra
python -m mcp_custom.tests.test_core --config config.yaml --only detector

# routing (needs OpenAI; pool connects but tolerates a down db)
python -m mcp_custom.tests.test_core --config config.yaml --only routing

# document stage (needs the worker service + a real file + OpenAI)
python -m mcp_custom.tests.test_core --config config.yaml --only document --file sam.pdf

# query stage (needs the MCP db server + OpenAI)
python -m mcp_custom.tests.test_core --config config.yaml --only query

# singleton lifecycle
python -m mcp_custom.tests.test_core --config config.yaml --only lifecycle

# full end-to-end
python -m mcp_custom.tests.test_core --config config.yaml --only full --file sam.pdf

# everything applicable
python -m mcp_custom.tests.test_core --config config.yaml --file sam.pdf

"""