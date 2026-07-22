# mcp_custom/pipeline/query_stage.py
"""
QueryStage — runs DB sub-agents (in parallel) against connected MCP databases,
injecting the document context + planner hints from the DocumentStage.
"""
import asyncio
from utils.logger import logger
from openai import AsyncOpenAI

from utils.config_loader import Config
from mcp_custom.core.pool import CapabilityPool
from mcp_custom.agents import SubAgent


class QueryStage:
    def __init__(self, config: Config, client: AsyncOpenAI,
                 pool: CapabilityPool):
        self.config = config
        self.client = client
        self.pool = pool

    async def run(self, targets: list[str], prompt: str,
                  extra_context: str,
                  pref_tools: set[str],
                  pref_tables: set[str]) -> dict[str, str]:
        db_targets = [t for t in targets
                      if self.pool.kind(t) == "mcp_db"
                      and self.pool.is_connected(t)]

        hint = ""
        if pref_tools or pref_tables:
            hint = (f"\n\nPLANNER HINTS — prefer tools {sorted(pref_tools)} "
                    f"and tables {sorted(pref_tables)}.")

        async def _run_db(name):
            cap = self.config.capabilities[name]
            sub = SubAgent(self.config, self.client,
                           self.pool.mcp(name), cap.description)
            try:
                return name, await sub.run(prompt,
                                           extra_context=extra_context + hint)
            except Exception as e:
                return name, f"[{name} error] {e}"

        return dict(await asyncio.gather(*(_run_db(n) for n in db_targets)))