# mcp_custom/pipeline/document_stage.py
"""
DocumentStage — runs file workers (OCR/PDF) and interprets their raw output
into LookupPlans, then builds the distilled context + planner hints the DB
stage will use. Deterministic parsing + one cheap LLM triage per document.
"""
import json
from utils.logger import logger
from utils.config_loader import Config
from mcp_custom.core.pool import CapabilityPool
from mcp_custom.agents import Interpreter, WorkerRunner
from mcp_custom.core.models import LookupPlan


class DocumentStageResult:
    def __init__(self):
        self.plans: dict[str, LookupPlan] = {}
        self.worker_raw: dict[str, str] = {}
        self.extra_context: str = ""
        self.pref_tools: set[str] = set()
        self.pref_tables: set[str] = set()


class DocumentStage:
    def __init__(self, config: Config, pool: CapabilityPool,
                 interpreter: Interpreter):
        self.config = config
        self.pool = pool
        self.interpreter = interpreter

    async def run(self, targets: list[str],
                  file_path: str | None) -> DocumentStageResult:
        result = DocumentStageResult()
        if not file_path:
            return result

        worker_targets = [t for t in targets
                          if self.pool.kind(t) == "http_worker"]

        for name in worker_targets:
            worker = self.pool.worker(name)
            raw = await WorkerRunner(worker).run(file_path)
            result.worker_raw[name] = raw

            # SHOW the actual raw output (this is what you need to debug)
            logger.debug(f"\n[document_stage] worker '{name}' @ {worker.url}")
            logger.debug(f"[document_stage] raw length: {len(raw)} chars")
            logger.debug(f"[document_stage] RAW OUTPUT:\n{raw[:1500]}")
            logger.debug("-" * 60)

            result.plans[name] = await self.interpreter.interpret(name, raw)
        # build distilled context + hints
        parts = []
        for name, plan in result.plans.items():
            parts.append(
                f"[{name} interpreted]\n"
                f"document_type: {plan.document_type}\n"
                f"extracted_fields: "
                f"{json.dumps(plan.extracted_fields, ensure_ascii=False)}\n"
                f"lookup_intent: {plan.lookup_intent}\n"
                f"notes: {plan.notes}"
            )
            result.pref_tools.update(plan.suggested_tools)
            result.pref_tables.update(plan.suggested_tables)

        # fallback: interpreter produced nothing -> pass raw text
        if not parts and result.worker_raw:
            parts = [f"[{n} raw output]\n{r[:4000]}"
                     for n, r in result.worker_raw.items()]

        result.extra_context = "\n\n".join(parts)
        return result