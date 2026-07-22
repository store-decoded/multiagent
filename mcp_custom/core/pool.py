# pool.py
"""
============================================================================
 mcp_custom/pool.py  —  Transport layer for all capabilities
============================================================================

Builds and manages the concrete connections behind each capability:

  MCPConnection   Speaks the MCP protocol over HTTP (streamable_http) to a
                  database server. Discovers tools, exposes them as OpenAI
                  tool schemas, and calls them.
  HTTPWorker      A deterministic HTTP service (OCR/PDF parser). No MCP, no
                  LLM. Multipart file upload mirroring a proven request.
  CapabilityPool  Given the typed Config, instantiates the right object per
                  capability 'kind' (mcp_db -> MCPConnection,
                  http_worker -> HTTPWorker) and manages their lifecycle.

Consumes the TYPED capability models from config_loader (config.capabilities),
following the project-wide config-injection pattern.
============================================================================
"""
import io
import os
import asyncio
from contextlib import AsyncExitStack
from utils.logger import logger
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from utils.config_loader import Config


# ---------------------------------------------------------------------------
# MCP connection (databases)
# ---------------------------------------------------------------------------
class MCPConnection:
    def __init__(self, name: str, url: str):
        self.name = name
        self.url = url
        self.session: ClientSession | None = None
        self._stack = AsyncExitStack()
        self._openai_tools: list[dict] = []
        self._tool_names: set[str] = set()

    async def connect(self):
        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            # headers={"Authorization": f"Bearer {TOKEN}"},  # auth hook
        )
        read, write, _ = await self._stack.enter_async_context(
            streamable_http_client(self.url, http_client=http_client)
        )
        self.session = await self._stack.enter_async_context(
            ClientSession(read, write)
        )
        await asyncio.wait_for(self.session.initialize(), timeout=15)
        await self._load_tools()
    
    async def _load_tools(self):
        resp = await self.session.list_tools()
        self._openai_tools.clear()
        self._tool_names.clear()
        for t in resp.tools:
            self._tool_names.add(t.name)
            self._openai_tools.append({
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description or "",
                    "parameters": t.inputSchema or
                                  {"type": "object", "properties": {}},
                },
            })

    @property
    def openai_tools(self) -> list[dict]:
        return self._openai_tools

    def has_tool(self, name: str) -> bool:
        return name in self._tool_names

    async def call_tool(self, name: str, arguments: dict) -> str:
        if not self.has_tool(name):
            return f"[error] tool {name!r} not on server {self.name}"
        result = await self.session.call_tool(name, arguments)
        parts = [getattr(c, "text", str(c)) for c in result.content]
        return "\n".join(parts)

    async def close(self):
        try:
            await self._stack.aclose()
        except Exception as e:
            # streamable-http teardown can raise cancel-scope/GeneratorExit
            # errors, especially if the connection never fully opened. Benign.
            logger.debug(f"[{self.name}] close warning (ignored): "
                  f"{type(e).__name__}: {e}")

    async def __aenter__(self):
        await self.connect()
        return self

    async def __aexit__(self, *exc):
        await self.close()


# ---------------------------------------------------------------------------
# HTTP worker (deterministic services: OCR / PDF)
# ---------------------------------------------------------------------------
class HTTPWorker:
    def __init__(self, name: str, url: str, description: str,
                 file_field: str = "request",
                 part_content_type: str = "multipart/form-data",
                 validator=None):
        self.name = name
        self.url = url
        self.description = description
        self.file_field = file_field
        self.part_content_type = part_content_type
        self.validator = validator
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(100.0, connect=10.0),
            headers={"accept": "application/json"},
        )

    async def call_bytes(self, file_bytes: bytes,
                         filename: str = "upload.bin") -> str:
        if self.validator is not None:
            ok, info = self.validator(file_bytes)
            if not ok:
                return f"[{self.name} validation-failed] {info}"

        files = [
            (self.file_field,
             (filename, io.BytesIO(file_bytes), self.part_content_type)),
        ]
        try:
            resp = await self._client.post(self.url, files=files)
            resp.raise_for_status()
            return resp.text
        except Exception as e:
            return f"[{self.name} error] {type(e).__name__}: {e}"

    async def call_file(self, path: str) -> str:
        with open(path, "rb") as f:
            data = f.read()
        return await self.call_bytes(data, filename=os.path.basename(path))

    async def close(self):
        await self._client.aclose()


# ---------------------------------------------------------------------------
# Unified pool — built from the TYPED Config
# ---------------------------------------------------------------------------
class CapabilityPool:
    def __init__(self, config: Config):
        self.config = config
        self._caps = config.capabilities            # dict[name -> typed model]
        self._mcp: dict[str, MCPConnection] = {}
        self._workers: dict[str, HTTPWorker] = {}
    async def connect_all(self):
        for name, cap in self._caps.items():
            if cap.kind == "mcp_db":
                conn = MCPConnection(name, cap.url)
                try:
                    await conn.connect()              # ← connect in THE MAIN TASK
                    self._mcp[name] = conn
                    logger.debug(f"[pool] connected mcp '{name}' @ {cap.url}")
                except Exception as e:
                    logger.debug(f"[pool] FAILED mcp '{name}' @ {cap.url}: "
                        f"{type(e).__name__}: {e}")
                    try:
                        await conn.close()
                    except Exception:
                        pass
            elif cap.kind == "http_worker":
                self._workers[name] = HTTPWorker(
                    name, cap.url, cap.description,
                    file_field=cap.file_field,
                    part_content_type=cap.part_content_type,
                )
                logger.debug(f"[pool] registered worker '{name}' @ {cap.url}")
    # ---- accessors ----
    def kind(self, name: str) -> str:
        return self._caps[name].kind

    def is_connected(self, name: str) -> bool:
        return name in self._mcp

    def worker(self, name: str) -> HTTPWorker:
        return self._workers[name]

    def mcp(self, name: str) -> MCPConnection:
        if name not in self._mcp:
            raise RuntimeError(f"MCP capability '{name}' is not connected.")
        return self._mcp[name]

    def names(self) -> list[str]:
        return list(self._caps.keys())

    async def close_all(self):
        # close MCP connections SEQUENTIALLY (same task as connect)
        for conn in self._mcp.values():
            await conn.close()
        # workers have no cancel scope — gather is fine
        await asyncio.gather(*(w.close() for w in self._workers.values()),
                            return_exceptions=True)