# mcp_custom/agents/subagent.py
"""
SubAgent — an LLM tool-calling loop scoped to ONE MCP database connection.
It explores/queries via the MCP tools and returns a natural-language answer.
Uses the capable model; enforces a step cap and trims tool output.
"""
import json
import asyncio
from utils.logger import logger
from openai import AsyncOpenAI

from utils.config_loader import Config
from mcp_custom.agents.base import BaseAgent
from mcp_custom.core.pool import MCPConnection


class SubAgent(BaseAgent):
    def __init__(self, config: Config, client: AsyncOpenAI,
                 conn: MCPConnection, description: str):
        super().__init__(config, client)
        self.conn = conn
        self.description = description

    def _system_prompt(self) -> str:
        return (
            f"You are a data analyst for the '{self.conn.name}' PostgreSQL "
            f"database ({self.description}).\n\n"

            "MANDATORY WORKFLOW — follow in order:\n"
            "  1. FIRST call `pg_plan(question)` with the user's question. It "
            "reads the catalog and tells you which tables/columns/tool to use.\n"
            "  2. Follow the plan's 'recommended_tool' and 'recommendation'. If it "
            "recommends a golden-query tool, use it; if it recommends pg_query, "
            "write SQL using the plan's matched tables/columns.\n"
            "  3. Call `pg_describe_table` for any table you need exact columns "
            "for.\n"
            "  4. NEVER write SQL or call a golden query before calling pg_plan.\n\n"

            "ADDITIONAL CONTEXT:\n"
            "  The user message MAY include a section titled 'ADDITIONAL CONTEXT "
            "(extracted from an uploaded document)'. This contains structured "
            "fields (e.g. national_id, vin, insurance_number, plate, full_name) "
            "that were parsed from a document the user provided.\n"
            "  - Treat these fields as the LOOKUP KEYS / filter VALUES for your "
            "query. They tell you WHAT to search for; pg_plan tells you WHERE "
            "(which table/column) to search.\n"
            "  - Prefer unique/indexed identifiers from this context (e.g. "
            "insurance_number, vin, national_id) as filters — they give precise, "
            "efficient lookups.\n"
            "  - If this context is present, your job is usually to FIND the "
            "matching record(s) in the database using these values and report "
            "back. Always cite which extracted field you used.\n"
            "  - If this section is absent, answer from the question alone.\n\n"

            "Answer with concrete values. If pg_plan finds no relevant tables, or "
            "no record matches the provided context, say so clearly."
        )
    async def run(self, prompt: str, extra_context: str = "") -> str:
        # extra_context (from the document stage) is attached to the USER message
        user_content = prompt
        if extra_context:
            user_content += (
                "\n\nADDITIONAL CONTEXT (extracted from an uploaded document — "
                "use these values as lookup keys/filters):\n" + extra_context
            )

        messages = [
            {"role": "system", "content": self._system_prompt()},   # workflow rules
            {"role": "user", "content": user_content},               # prompt + doc data
        ]

        for step in range(self.config.limits.max_subagent_steps):
            # force pg_plan on the first turn (catalog guarantee)
            tool_choice = "auto"
            if step == 0 and self.conn.has_tool("pg_plan"):
                tool_choice = {"type": "function",
                            "function": {"name": "pg_plan"}}

            resp = await self.client.chat.completions.create(
                model=self.config.models.subagent,
                messages=messages,
                tools=self.conn.openai_tools,
                tool_choice=tool_choice,
                temperature=0,
            )
            msg = resp.choices[0].message
            messages.append(msg)

            if not msg.tool_calls:
                return msg.content or ""

            cap = self.config.limits.tool_output_cap

            async def _exec(tc):
                args = json.loads(tc.function.arguments or "{}")
                out = await self.conn.call_tool(tc.function.name, args)
                return tc.id, out[:cap]

            results = await asyncio.gather(*(_exec(tc) for tc in msg.tool_calls))
            for cid, out in results:
                messages.append({"role": "tool", "tool_call_id": cid,
                                "content": out})

        return f"[{self.conn.name}] stopped: max steps reached."