# mcp_custom/agents/base.py
"""
BaseAgent — the unified foundation every agent inherits.

Enforces the project-wide CONFIG-INJECTION pattern:
    every agent receives a shared `Config` and an OpenAI client,
    and stores them as self.config / self.client.

This guarantees all agents pull model names, limits, and settings from the
same injected config instance (no globals, no per-class config loading).
"""
from openai import AsyncOpenAI

from utils.config_loader import Config


class BaseAgent:
    def __init__(self, config: Config, client: AsyncOpenAI):
        self.config = config
        self.client = client