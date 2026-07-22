# openapi_server.py
"""
Production-ready FastAPI wrapper for PostgreSQL MCP server.
Run: uvicorn openapi_server:app --host 0.0.0.0 --port 8000
"""
import os
import logging
from contextlib import asynccontextmanager
from typing import Any
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

SERVER_PARAMS = StdioServerParameters(
    command=os.getenv("MCP_COMMAND", "uv"),
    args=os.getenv("MCP_ARGS", "run python mcp_custom/server/postgress.py").split(),
    env={
        "PG_URL": "postgresql://192.168.78.146:30555/bimebazar",
        "PG_USER": "ai_user",
        "PG_PASSWORD": "98F#47C2trSuXGb",
        "PG_ALLOW_WRITE": os.getenv("PG_ALLOW_WRITE", "0"),
    },
)

_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Starting MCP session...")
    async with stdio_client(SERVER_PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            _state["session"] = session
            tools = await session.list_tools()
            _state["tools"] = {t.name: t for t in tools.tools}
            log.info("MCP ready. Tools: %s", list(_state["tools"]))
            yield
    _state.clear()
    log.info("MCP session closed.")


app = FastAPI(title="PostgreSQL MCP API", version="1.0.0", lifespan=lifespan)


async def call(tool: str, args: dict) -> Any:
    if tool not in _state.get("tools", {}):
        raise HTTPException(404, f"Tool '{tool}' not found")
    try:
        result = await _state["session"].call_tool(tool, args)
        return result.content
    except Exception as e:
        log.exception("Tool call failed: %s", tool)
        raise HTTPException(500, str(e))


# ── Models ────────────────────────────────────────────────────────────────────

class QueryInput(BaseModel):
    sql: str

class TableInput(BaseModel):
    schema_name: str = "public"

class CreateTableInput(BaseModel):
    table_name: str
    columns: dict[str, str]          # {"col_name": "col_type", ...}
    schema_name: str = "public"


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/tools", summary="List available MCP tools")
async def list_tools():
    return [
        {
            "name": t.name,
            "description": t.description,
            "inputSchema": t.inputSchema,
        }
        for t in _state.get("tools", {}).values()
    ]


@app.post("/pg_query")
async def pg_query(body: QueryInput):
    return await call("pg_query", {"sql": body.sql})


@app.post("/pg_list_tables")
async def pg_list_tables(body: TableInput):
    return await call("pg_list_tables", {"schema": body.schema_name})


@app.post("/pg_create_table")
async def pg_create_table(body: CreateTableInput):
    return await call(
        "pg_create_table",
        {
            "table_name": body.table_name,
            "columns": body.columns,
            "schema": body.schema_name,
        },
    )


@app.get("/health")
async def health():
    ok = "session" in _state
    if not ok:
        raise HTTPException(503, "MCP session not ready")
    return {"status": "ok", "tools": list(_state["tools"])}
