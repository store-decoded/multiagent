# mcp_custom/orchestrator.py
"""
Orchestrator — thin coordinator of the multi-capability MCP system.

Owns the singleton lifecycle (connect/shutdown) and the shared Config + OpenAI
client, then wires the pipeline stages together:

    detect file  ->  RoutingPolicy  ->  DocumentStage  ->  QueryStage  ->  Synthesizer

All heavy logic lives in routing/ and pipeline/. This file stays small.
"""
import asyncio
from utils.logger import logger
from openai import AsyncOpenAI

from utils.config_loader import Config
from mcp_custom.core.pool import CapabilityPool
from mcp_custom.agents import Router, Synthesizer, Interpreter
from mcp_custom.routing import FileDetector, RoutingPolicy
from mcp_custom.pipeline import DocumentStage, QueryStage
from mcp_custom.core.models import AskResult


class _Orchestrator:
    _instance: "_Orchestrator | None" = None
    _lock = asyncio.Lock()

    def __init__(self, config: Config):
        self.config = config
        self._ready = False
        self._client = AsyncOpenAI(
            base_url=config.openai.base_url,
            api_key=config.openai.api_key,
        )
        self._pool = CapabilityPool(config)

        # agents (config-injected)
        self._router = Router(config, self._client)
        self._synth = Synthesizer(config, self._client)
        self._interpreter = Interpreter(config, self._client)

        # routing + pipeline stages
        self._routing = RoutingPolicy(config, self._router, self._pool)
        self._doc_stage = DocumentStage(config, self._pool, self._interpreter)
        self._query_stage = QueryStage(config, self._client, self._pool)

    # ---- singleton lifecycle ----
    @classmethod
    async def get(cls, config: Config) -> "_Orchestrator":
        if cls._instance is None:
            async with cls._lock:
                if cls._instance is None:
                    inst = cls(config)
                    await inst._startup()
                    cls._instance = inst
        return cls._instance

    async def _startup(self):
        await self._pool.connect_all()
        self._ready = True
        logger.debug(f"[orchestrator] ready — capabilities: {self._pool.names()}")
        for name in self._pool.names():
            cap = self.config.capabilities[name]
            logger.debug(f"    {name:6} kind={cap.kind:12} url={cap.url}")

    # ---- main pipeline ----
    async def ask(self, prompt: str, file_path: str | None = None) -> AskResult:
        file_kind = FileDetector.detect(file_path)
        targets = await self._routing.decide(prompt, file_kind)
        logger.debug(f"[orchestrator] file_kind={file_kind}  routed_to={targets}")

        doc = await self._doc_stage.run(targets, file_path)
        logger.debug(doc.extra_context)
        logger.debug(doc.pref_tools)
        logger.debug(doc.pref_tables)
        db_results = await self._query_stage.run(
            targets, prompt, doc.extra_context, doc.pref_tools, doc.pref_tables,
        )

        # assemble everything the synthesizer sees
        merged = dict(db_results)
        for name, raw in doc.worker_raw.items():
            merged[f"{name}_raw"] = raw[:2000]

        answer = await self._synth.synthesize(prompt, merged)

        return AskResult(
            answer=answer,
            routed_to=targets,
            plans=doc.plans,               # dict[str, LookupPlan]
            per_capability=merged,
        )

    async def shutdown(self):
        await self._pool.close_all()
        _Orchestrator._instance = None
        self._ready = False


# ---------------------------------------------------------------------------
# public facade
# ---------------------------------------------------------------------------
class Orchestrator:
    """Public entry point. A Config must be provided the FIRST time (it builds
    the singleton). Subsequent calls reuse the same instance."""

    @staticmethod
    async def ask(config: Config, prompt: str,
                  file_path: str | None = None) -> AskResult:
        inst = await _Orchestrator.get(config)
        return await inst.ask(prompt, file_path)

    @staticmethod
    async def shutdown() -> None:
        if _Orchestrator._instance is not None:
            await _Orchestrator._instance.shutdown()