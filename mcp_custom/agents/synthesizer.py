# mcp_custom/agents/synthesizer.py
"""
Synthesizer — merges multiple per-capability results into ONE coherent answer.
Short-circuits (no LLM call) when there is only a single result.
"""
from openai import AsyncOpenAI
from utils.logger import logger
from utils.config_loader import Config
from mcp_custom.agents.base import BaseAgent
from pprint import pprint

# mcp_custom/agents/synthesizer.py
class Synthesizer(BaseAgent):
    async def synthesize(self, prompt: str, results: dict[str, str]) -> str:
        if not results:
            return "No capability produced any result for this question."
        pprint(results)
        ctx = "\n\n".join(f"### From {k}:\n{v}" for k, v in results.items())
        system = (
            "You are answering the user's question using the gathered results "
            "below (which may include database answers and/or raw document "
            "extraction). Read them, extract the relevant facts, and give a "
            "direct, concise answer to the QUESTION. If the answer isn't "
            "present, say so clearly. Do NOT just echo raw JSON."
        )
        resp = await self.client.chat.completions.create(
            model=self.config.models.synth,
            messages=[
                {"role": "system", "content": system},
                {"role": "user",
                 "content": f"QUESTION:\n{prompt}\n\nGATHERED RESULTS:\n{ctx}"},
            ],
            temperature=0,
        )
        return resp.choices[0].message.content