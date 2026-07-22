"""
FastMCP server exposing the Nimbus Retail 3-DB environment as ONE semantic tool.
The MCP client's LLM never sees list_tables/describe_table — all retrieval and
schema pruning happen server-side via LlamaIndex.
"""

from mcp.server.fastmcp import FastMCP
from engines import route_question, DB_DESCRIPTIONS

mcp = FastMCP("nimbus-retail")


@mcp.tool()
def ask_nimbus(question: str, mode: str = "auto") -> str:
    """
    Answer a natural-language question over Nimbus Retail's 3 PostgreSQL databases
    (billing, inventory, analytics).

    The server automatically:
      1. Routes to the correct database.
      2. Retrieves the top-k relevant tables from a vector index over
         enriched table descriptions (enum values embedded inline).
      3. Generates SQL against the pruned schema.
      4. Executes and returns a natural-language answer.

    Args:
        question: The user's natural-language question.
        mode: 'auto' (default) for single-DB routing.
              'bill_x_anal' to force a billing↔analytics cross-DB join.
              'inv_x_anal'  to force an inventory↔analytics cross-DB join.

    Examples:
        ask_nimbus("How many premium customers signed up last month?")
        ask_nimbus("Which SKUs are below reorder point in EU warehouses?")
        ask_nimbus("Top 10 spenders by device type", mode="bill_x_anal")
    """
    try:
        return route_question(question, mode=mode)
    except Exception as e:
        return f"Query failed: {type(e).__name__}: {e}"


@mcp.tool()
def list_databases() -> dict:
    """Return the natural-language descriptions of the 3 available databases.
    Useful for the client LLM to decide when to invoke cross-DB modes."""
    return DB_DESCRIPTIONS


if __name__ == "__main__":
    mcp.run(transport="stdio")