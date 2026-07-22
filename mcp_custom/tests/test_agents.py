# mcp_custom/agents/test.py
"""
============================================================================
 mcp_custom/agents/test.py  —  Verbose isolation tests for the agent layer
============================================================================

Runs each agent class ALONE so you can verify it works and SEE its exact
input/output. Follows the config-injection pattern: one Config + one client
are built here and injected into every agent (mirrors the orchestrator).

USAGE
-----
    python -m mcp_custom.agents.test --config config.yaml --only router
    python -m mcp_custom.agents.test --config config.yaml            # runs all
    python -m mcp_custom.agents.test --config config.yaml --file sam.pdf

DEPENDENCIES PER TEST
---------------------
  router        -> OpenAI only
  interpreter   -> OpenAI only (uses fake parser output)
  synthesizer   -> OpenAI only (uses fake results)
  worker_runner -> a live HTTP worker (OCR/PDF) + a real file
  subagent      -> a live MCP database server + OpenAI
  full_chain    -> worker + interpreter + subagent + synthesizer (all live)

Each test is VERBOSE: it prints what it sends and what it receives.
============================================================================
"""
import sys
import json
import asyncio
import argparse
from utils.logger import logger
from openai import AsyncOpenAI

from utils.config_loader import Config
from mcp_custom.core.pool import MCPConnection, HTTPWorker
from mcp_custom.agents import (
    Router, SubAgent, Interpreter, Synthesizer, WorkerRunner,
)


# ---------------------------------------------------------------------------
# pretty printing helpers
# ---------------------------------------------------------------------------
def banner(title: str):
    logger.debug("\n" + "=" * 70)
    logger.debug(f"  {title}")
    logger.debug("=" * 70)


def kv(label: str, value):
    logger.debug(f"  {label:22}: {value}")


def block(label: str, text: str, limit: int = 1200):
    logger.debug(f"\n  --- {label} ---")
    logger.debug(text[:limit])
    if len(text) > limit:
        logger.debug(f"  ... [truncated, total {len(text)} chars]")


# ---------------------------------------------------------------------------
# shared setup: build ONE config + ONE client (injection pattern)
# ---------------------------------------------------------------------------
def build_client(config: Config) -> AsyncOpenAI:
    return AsyncOpenAI(
        base_url=config.openai.base_url,
        api_key=config.openai.api_key,
    )


# ---------------------------------------------------------------------------
# 1) Router  (OpenAI only)
# ---------------------------------------------------------------------------
async def test_router(config: Config, client: AsyncOpenAI):
    banner("TEST: Router.route()")
    router = Router(config, client)

    cases = [
        ("how many confirmed orders last month?", "none"),
        ("parse the fields in this scanned image", "image"),
        ("tell me the duration of this policy", "pdf"),
        ("does the policy in this pdf exist in our orders?", "pdf"),
    ]
    for prompt, file_kind in cases:
        kv("prompt", prompt)
        kv("file_kind", file_kind)
        picked = await router.route(prompt, file_kind)
        kv("-> routed_to", picked)
        logger.debug("-" * 50)


# ---------------------------------------------------------------------------
# 2) Interpreter  (OpenAI only — fake parser output)
# ---------------------------------------------------------------------------
async def test_interpreter(config: Config, client: AsyncOpenAI):
    banner("TEST: Interpreter.interpret()")
    interp = Interpreter(config, client)

    fake_prism = json.dumps({
        "result": {
            "extraction": {
                "policy_number": "INS-2024-99812",
                "vin": "WVWZZZ1KZAW000001",
                "plate": "22-345-ب-11",
                "model": "Peugeot 206",
                "production_year": 2018,
                "insuree": {"full_name": "Ali Rezaei",
                            "national_id": "0012345678"},
            }
        }
    }, ensure_ascii=False)

    block("raw parser output (fake prism)", fake_prism)
    plan = await interp.interpret("pdf", fake_prism)

    kv("document_type", plan.document_type)
    kv("extracted_fields", plan.extracted_fields)
    kv("suggested_tables", plan.suggested_tables)
    kv("suggested_tools", plan.suggested_tools)
    kv("lookup_intent", plan.lookup_intent)
    kv("confidence", plan.confidence)
    kv("notes", plan.notes)


# ---------------------------------------------------------------------------
# 3) Synthesizer  (OpenAI only — fake results)
# ---------------------------------------------------------------------------
async def test_synthesizer(config: Config, client: AsyncOpenAI):
    banner("TEST: Synthesizer.synthesize()")
    synth = Synthesizer(config, client)

    logger.debug("\n  [case A] single result -> should return verbatim (no LLM call)")
    one = await synth.synthesize("q", {"db1": "There were 3,412 orders."})
    block("single result output", one)

    logger.debug("\n  [case B] multiple results -> LLM merges")
    many = await synth.synthesize(
        "compare orders vs billing last month",
        {
            "db1": "db1: 3,412 confirmed orders in May.",
            "db4": "db4: $1,204,880 billed across 3,180 invoices in May.",
        },
    )
    block("merged output", many)


# ---------------------------------------------------------------------------
# 4) WorkerRunner  (needs a live HTTP worker + a real file)
# ---------------------------------------------------------------------------
async def test_worker_runner(config: Config, client: AsyncOpenAI,
                             file_path: str | None):
    banner("TEST: WorkerRunner.run()  (live HTTP worker)")
    if not file_path:
        logger.debug("  SKIPPED: pass --file <path> to test a worker.")
        return

    # pick the worker by file extension
    ext = file_path.lower().rsplit(".", 1)[-1]
    cap_name = "pdf" if ext == "pdf" else "ocr"
    cap = config.capabilities.get(cap_name)
    if cap is None or cap.kind != "http_worker":
        logger.debug(f"  SKIPPED: no http_worker capability '{cap_name}' in config.")
        return

    kv("using capability", cap_name)
    kv("worker url", cap.url)
    kv("file_field", cap.file_field)
    kv("part_content_type", cap.part_content_type)

    worker = HTTPWorker(
        name=cap_name, url=cap.url, description=cap.description,
        file_field=cap.file_field, part_content_type=cap.part_content_type,
    )
    runner = WorkerRunner(worker)

    kv("file", file_path)
    raw = await runner.run(file_path)
    block("raw worker output", raw, limit=2000)
    await worker.close()


# ---------------------------------------------------------------------------
# 5) SubAgent  (needs a live MCP database server + OpenAI)
# ---------------------------------------------------------------------------
async def test_subagent(config: Config, client: AsyncOpenAI):
    banner("TEST: SubAgent.run()  (live MCP database)")

    # find the first mcp_db capability
    db_name = next((n for n, c in config.capabilities.items()
                    if c.kind == "mcp_db"), None)
    if db_name is None:
        logger.debug("  SKIPPED: no mcp_db capability in config.")
        return

    cap = config.capabilities[db_name]
    kv("db capability", db_name)
    kv("mcp url", cap.url)

    conn = MCPConnection(db_name, cap.url)
    try:
        await conn.connect()
        kv("connected tools", sorted(conn._tool_names))
    except Exception as e:
        logger.debug(f"  SKIPPED: could not connect MCP server: {e}")
        return

    sub = SubAgent(config, client, conn, cap.description)

    logger.debug("\n  [Q1] plain question")
    ans1 = await sub.run("How many rows are in the biggest table?")
    block("answer 1", ans1)

    logger.debug("\n  [Q2] with extra_context (simulated interpreter plan)")
    ans2 = await sub.run(
        "Is there an order with this insurance number?",
        extra_context='{"insurance_number": "INS-2024-99812"}',
    )
    block("answer 2", ans2)

    await conn.close()


# ---------------------------------------------------------------------------
# 6) Full chain  (worker -> interpreter -> subagent -> synthesizer)
# ---------------------------------------------------------------------------
async def test_full_chain(config: Config, client: AsyncOpenAI,
                          file_path: str | None):
    banner("TEST: FULL CHAIN  worker -> interpreter -> subagent -> synth")
    if not file_path:
        logger.debug("  SKIPPED: pass --file <path> for the full chain.")
        return

    # 1. worker
    ext = file_path.lower().rsplit(".", 1)[-1]
    cap_name = "pdf" if ext == "pdf" else "ocr"
    cap = config.capabilities.get(cap_name)
    if cap is None:
        logger.debug(f"  SKIPPED: no capability '{cap_name}'.")
        return
    worker = HTTPWorker(cap_name, cap.url, cap.description,
                        file_field=cap.file_field,
                        part_content_type=cap.part_content_type)
    raw = await WorkerRunner(worker).run(file_path)
    block("1) raw worker output", raw, limit=1500)
    await worker.close()

    # 2. interpreter
    plan = await Interpreter(config, client).interpret(cap_name, raw)
    kv("2) extracted_fields", plan.extracted_fields)
    kv("   lookup_intent", plan.lookup_intent)

    # 3. subagent
    db_name = next((n for n, c in config.capabilities.items()
                    if c.kind == "mcp_db"), None)
    db_answer = "(no db capability)"
    if db_name:
        cap_db = config.capabilities[db_name]
        conn = MCPConnection(db_name, cap_db.url)
        try:
            await conn.connect()
            sub = SubAgent(config, client, conn, cap_db.description)
            ctx = json.dumps(plan.__dict__, ensure_ascii=False)
            db_answer = await sub.run("Answer the user's question using this "
                                      "document context.",
                                      extra_context=ctx)
            await conn.close()
        except Exception as e:
            db_answer = f"[db error] {e}"
    block("3) db sub-agent answer", db_answer)

    # 4. synthesizer
    final = await Synthesizer(config, client).synthesize(
        "answer the document question",
        {cap_name: raw[:500], db_name or "db": db_answer},
    )
    block("4) synthesized final answer", final)


# ---------------------------------------------------------------------------
# runner / CLI
# ---------------------------------------------------------------------------
TESTS = {
    "router":        test_router,
    "interpreter":   test_interpreter,
    "synthesizer":   test_synthesizer,
    "worker_runner": None,   # handled specially (needs file)
    "subagent":      test_subagent,
    "full_chain":    None,   # handled specially (needs file)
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

    async def maybe(name, coro):
        if only in (None, name):
            await coro

    # OpenAI-only tests
    await maybe("router",        test_router(config, client))
    await maybe("interpreter",   test_interpreter(config, client))
    await maybe("synthesizer",   test_synthesizer(config, client))
    # file-dependent
    await maybe("worker_runner", test_worker_runner(config, client, args.file))
    # live-service tests
    await maybe("subagent",      test_subagent(config, client))
    await maybe("full_chain",    test_full_chain(config, client, args.file))

    banner("DONE")


def main():
    p = argparse.ArgumentParser(description="Verbose agent isolation tests")
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--only", choices=list(TESTS.keys()), default=None,
                   help="run only one test (default: run all applicable)")
    p.add_argument("--file", default=None,
                   help="path to an image/PDF for worker/full_chain tests")
    args = p.parse_args()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()


"""
# test just the router (only needs OpenAI)
python -m mcp_custom.agents.test --config config.yaml --only router

# test the interpreter (uses fake prism output, only needs OpenAI)
python -m mcp_custom.agents.test --config config.yaml --only interpreter

# test the synthesizer (fake results, only needs OpenAI)
python -m mcp_custom.agents.test --config config.yaml --only synthesizer

# test a live PDF worker (needs the prism service up + a real file)
python -m mcp_custom.agents.test --config config.yaml --only worker_runner --file sam.pdf

# test the DB sub-agent (needs the MCP server up)
python -m mcp_custom.agents.test --config config.yaml --only subagent

# run the whole chain end-to-end (needs ALL services + a file)
python -m mcp_custom.agents.test --config config.yaml --only full_chain --file sam.pdf

# run everything applicable
python -m mcp_custom.agents.test --config config.yaml --file sam.pdf
"""