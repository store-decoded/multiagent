# query_builder.py
"""Builds SQL from the declarative catalog (joins + golden queries)."""
from mcp_custom.server.models import Catalog, GoldenQuery


def build_golden_sql(catalog: Catalog, gq: GoldenQuery,
                     filters: dict, since: str, until: str,
                     limit: int) -> tuple[str, list]:
    """Return (sql, params) for a golden query. Values are parameterized."""
    schema = catalog.schema_name
    rel = catalog.relationships.get(gq.base)
    base_alias = rel.alias if rel else "t"

    # SELECT
    select_parts = [f'{expr} AS "{name}"' for name, expr in gq.select.items()]

    # FROM + JOINs (only the ones this query uses)
    from_clause = f'"{schema}".{gq.base} AS {base_alias}'
    if rel:
        for join_name in gq.use_joins:
            j = rel.joins.get(join_name)
            if j is None:
                raise ValueError(f"golden query references unknown join "
                                 f"{join_name!r} on {gq.base!r}")
            from_clause += (f'\n  {j.type} "{schema}".{j.table} '
                            f'AS {j.alias} ON {j.on}')

    # WHERE (parameterized)
    where, params = [], []
    for key, val in filters.items():
        if key not in gq.filterable:
            raise ValueError(f"filter {key!r} not allowed. "
                             f"allowed: {gq.filterable}")
        where.append(f"{gq.select[key]} = %s")
        params.append(val)

    if since and gq.date_column:
        where.append(f"{gq.date_column} >= %s")
        params.append(since)
    if until and gq.date_column:
        where.append(f"{gq.date_column} <= %s")
        params.append(until)

    where_clause = ("\nWHERE " + " AND ".join(where)) if where else ""
    order_clause = f"\nORDER BY {gq.order_by}" if gq.order_by else ""
    group_clause = ("\nGROUP BY " + ", ".join(gq.group_by)) if gq.group_by else ""
    limit_clause = "" if gq.aggregate else f"\nLIMIT {limit}"

    sql = ("SELECT\n  " + ",\n  ".join(select_parts) +
        f"\nFROM {from_clause}" + where_clause + group_clause +
        order_clause + limit_clause)
    return sql, params