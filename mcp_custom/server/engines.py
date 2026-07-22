"""
Builds per-DB SQLTableRetrieverQueryEngines, a top-level SQLRouterQueryEngine,
and a SQLJoinQueryEngine for cross-DB questions.
"""

import os
from sqlalchemy import create_engine
from llama_index.core import SQLDatabase, VectorStoreIndex, Settings
from llama_index.core.objects import (
    ObjectIndex,
    SQLTableNodeMapping,
    SQLTableSchema,
)
from llama_index.core.indices.struct_store import SQLTableRetrieverQueryEngine
from llama_index.core.query_engine import (
    SQLJoinQueryEngine,
    RouterQueryEngine,
)
from llama_index.core.tools import QueryEngineTool
from llama_index.core.selectors import LLMSingleSelector
from llama_index.llms.openai import OpenAI
from llama_index.embeddings.openai import OpenAIEmbedding

from schema_metadata import (
    BILLING_TABLES,
    INVENTORY_TABLES,
    ANALYTICS_TABLES,
    DB_DESCRIPTIONS,
)

# --- global model config ---
Settings.llm = OpenAI(model="gpt-4o-mini", temperature=0)
Settings.embed_model = OpenAIEmbedding(model="text-embedding-3-small")

# --- connection strings (adjust for your environment) ---
BILLING_URL   = os.getenv("BILLING_URL",   "postgresql+psycopg://user:pw@localhost:5432/billing_db")
INVENTORY_URL = os.getenv("INVENTORY_URL", "postgresql+psycopg://user:pw@localhost:5432/inventory_db")
ANALYTICS_URL = os.getenv("ANALYTICS_URL", "postgresql+psycopg://user:pw@localhost:5432/analytics_db")


def _build_engine_for_db(url: str, table_descs, include_tables):
    """Build a schema-retrieval-backed query engine for one Postgres DB."""
    sa_engine = create_engine(url)
    sql_db = SQLDatabase(sa_engine, include_tables=include_tables)

    # Wrap each table with its enriched context string
    table_schemas = [
        SQLTableSchema(table_name=t.name, context_str=t.context)
        for t in table_descs
    ]

    node_mapping = SQLTableNodeMapping(sql_db)
    obj_index = ObjectIndex.from_objects(
        table_schemas,
        node_mapping,
        VectorStoreIndex,
    )

    return SQLTableRetrieverQueryEngine(
        sql_database=sql_db,
        table_retriever=obj_index.as_retriever(similarity_top_k=3),
    )


# Build one engine per DB
billing_engine = _build_engine_for_db(
    BILLING_URL, BILLING_TABLES,
    include_tables=[t.name for t in BILLING_TABLES],
)
inventory_engine = _build_engine_for_db(
    INVENTORY_URL, INVENTORY_TABLES,
    include_tables=[t.name for t in INVENTORY_TABLES],
)
analytics_engine = _build_engine_for_db(
    ANALYTICS_URL, ANALYTICS_TABLES,
    include_tables=[t.name for t in ANALYTICS_TABLES],
)


# --- Wrap each as a tool for the router ---
billing_tool = QueryEngineTool.from_defaults(
    query_engine=billing_engine,
    name="billing_db",
    description=DB_DESCRIPTIONS["billing"],
)
inventory_tool = QueryEngineTool.from_defaults(
    query_engine=inventory_engine,
    name="inventory_db",
    description=DB_DESCRIPTIONS["inventory"],
)
analytics_tool = QueryEngineTool.from_defaults(
    query_engine=analytics_engine,
    name="analytics_db",
    description=DB_DESCRIPTIONS["analytics"],
)


# --- Single-DB router: picks ONE database ---
router_engine = RouterQueryEngine(
    selector=LLMSingleSelector.from_defaults(),
    query_engine_tools=[billing_tool, inventory_tool, analytics_tool],
)


# --- Cross-DB join engine: for questions spanning 2 DBs ---
# Common pairings for Nimbus Retail:
#   billing + analytics: "top spending customers by device"
#   inventory + analytics: "most-viewed products vs. stock levels"
billing_x_analytics = SQLJoinQueryEngine(
    sql_query_tool=billing_tool,
    other_query_tool=analytics_tool,
    llm=Settings.llm,
)

inventory_x_analytics = SQLJoinQueryEngine(
    sql_query_tool=inventory_tool,
    other_query_tool=analytics_tool,
    llm=Settings.llm,
)


def route_question(question: str, mode: str = "auto") -> str:
    """
    mode:
      'auto'        → single-DB routing
      'bill_x_anal' → cross-DB join between billing + analytics
      'inv_x_anal'  → cross-DB join between inventory + analytics
    """
    if mode == "bill_x_anal":
        return str(billing_x_analytics.query(question))
    if mode == "inv_x_anal":
        return str(inventory_x_analytics.query(question))
    return str(router_engine.query(question))