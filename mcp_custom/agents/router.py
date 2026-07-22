# mcp_custom/agents/router.py
"""
Router — the CAPABILITY ROUTER.

Given a user prompt and the kind of attached file, decides WHICH capabilities
(databases and/or workers) should handle the request. This is the extension
point for adding new routing logic: subclass Router or edit the routing
prompt/rules here without touching the other agents.
"""
import json
from utils.logger import logger
from openai import AsyncOpenAI

from utils.config_loader import Config
from mcp_custom.agents.base import BaseAgent
from pprint import pprint

class Router(BaseAgent):
    def __init__(self, config: Config, client: AsyncOpenAI):
        super().__init__(config, client)
        self._descriptions = config.capability_descriptions()
        self._kinds = {n: c.kind for n, c in config.capabilities.items()}
    def _system_prompt(self, file_kind: str) -> str:
        # separate dbs from workers for clearer instructions
        dbs = {n: d for n, d in self._descriptions.items()
            if self._kinds[n] == "mcp_db"}
        workers = {n: d for n, d in self._descriptions.items()
                if self._kinds[n] == "http_worker"}

        return (
            "You are a routing classifier. Choose the capabilities needed to "
            "answer the user's question.\n\n"
            "FILE RULES (deterministic):\n"
            "  - file_kind == 'pdf'   -> include the pdf worker.\n"
            "  - file_kind == 'image' -> include the ocr worker.\n"
            "  - file_kind == 'none'  -> include no file worker.\n\n"
            "DATABASE SELECTION (semantic — think carefully):\n"
            "  - Read each database's description below.\n"
            "  - Include ONLY the database(s) whose content can actually answer "
            "the question. Do NOT include databases that are unrelated.\n"
            "  - If a document was provided and its data must be looked up, pick "
            "the database that stores that kind of data.\n"
            "  - If NO database is relevant, return none of them.\n"
            "  - If SEVERAL are relevant, include all of them.\n\n"
            f"FILE_KIND: {file_kind}\n\n"
            f"DATABASES:\n{json.dumps(dbs, indent=2)}\n\n"
            f"FILE_WORKERS:\n{json.dumps(workers, indent=2)}\n\n"
            "Respond ONLY as JSON: "
            "{\"capabilities\": [...], \"reason\": \"why each was chosen\"}."
        )

    async def route(self, prompt: str, file_kind: str) -> list[str]:
        resp = await self.client.chat.completions.create(
            model=self.config.models.router,
            messages=[
                {"role": "system", "content": self._system_prompt(file_kind)},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0,
        )
        logger.debug(f"[router] prompt={prompt}")
        data = json.loads(resp.choices[0].message.content)
        logger.debug(f"[router] interpreted capabilities: {data}")
        picked = [c for c in data.get("capabilities", [])
                  if c in self._descriptions]
        # fallback: if the model returns nothing valid, allow all capabilities
        return picked or list(self._descriptions.keys())