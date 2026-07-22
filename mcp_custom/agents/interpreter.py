# mcp_custom/agents/interpreter.py
"""
Interpreter — reads RAW parser output (prism/percept) and produces a structured
LookupPlan for the DB sub-agent. Pure triage: no DB access, no tools, cheap
model. To support a new document source, add a prompt to INTERPRETER_PROMPTS.
"""
import json

from openai import AsyncOpenAI
from utils.logger import logger
from utils.config_loader import Config
from mcp_custom.agents.base import BaseAgent
from mcp_custom.core.models import LookupPlan
from mcp_custom.agents.interpret_prompts import (
    INTERPRETER_PROMPTS, PRISM_INTERPRETER_SYSTEM,
)

_RAW_INPUT_CAP = 15000


class Interpreter(BaseAgent):
    def __init__(self, config: Config, client: AsyncOpenAI):
        super().__init__(config, client)

    async def interpret(self, source: str, raw_output: str) -> LookupPlan:
        system = INTERPRETER_PROMPTS.get(source, PRISM_INTERPRETER_SYSTEM)
        resp = await self.client.chat.completions.create(
            model=self.config.models.router,   # cheap: triage
            messages=[
                {"role": "system", "content": system},
                {"role": "user",
                 "content": f"PARSED DOCUMENT OUTPUT:\n{raw_output[:_RAW_INPUT_CAP]}"},
            ],
            response_format={"type": "json_object"},
            temperature=0,
        )
        data = json.loads(resp.choices[0].message.content)
        logger.debug(f"[interpreter] source={source}  interpreted plan: {data}")
        return LookupPlan.from_json(data)