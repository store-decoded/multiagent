# generate_catalog.py
"""
============================================================================
 generate_catalog.py — Introspect a PostgreSQL DB into a starter catalog.yaml
============================================================================
Run ONCE (or when the schema changes). Produces catalog_draft.yaml which you
then edit by hand:
  * fill in table/column descriptions and keywords
  * delete orphan tables (approx_rows: 0) you don't need
  * define golden_queries for your common join patterns

Relationships (joins) are AUTO-DERIVED from real foreign keys — no manual
join writing. Golden queries are left as a commented example for you to fill.

USAGE
-----
  PG_URL=postgresql://host:5432/db PG_USER=u PG_PASSWORD=p \
      python generate_catalog.py --schema public --out catalog_draft.yaml
============================================================================
"""
import os
import argparse

import yaml
import psycopg2


# ---------------------------------------------------------------------------
# db connection
# ---------------------------------------------------------------------------
def _dsn() -> str:
    url = os.getenv("PG_URL", "postgresql://192.168.78.146:30555/bimebazar")
    user, pw = os.getenv("PG_USER", "ai_user"), os.getenv("PG_PASSWORD", "98F#47C2trSuXGb")

    if user and pw and "://" in url:
        proto, rest = url.split("://", 1)
        url = f"{proto}://{user}:{pw}@{rest}"
    return url


# ---------------------------------------------------------------------------
# introspection queries
# ---------------------------------------------------------------------------
def fetch_tables(cur, schema: str) -> list[dict]:
    cur.execute("""
        SELECT t.table_name,
               COALESCE(s.n_live_tup, 0) AS approx_rows,
               obj_description(c.oid) AS comment
        FROM information_schema.tables t
        JOIN pg_class c ON c.relname = t.table_name
        JOIN pg_namespace n ON n.oid = c.relnamespace
                            AND n.nspname = t.table_schema
        LEFT JOIN pg_stat_user_tables s ON s.relid = c.oid
        WHERE t.table_schema = %s AND t.table_type = 'BASE TABLE'
        ORDER BY approx_rows DESC, t.table_name
    """, (schema,))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def fetch_columns(cur, schema: str) -> dict[str, list[dict]]:
    cur.execute("""
        SELECT c.table_name, c.column_name, c.data_type,
               c.is_nullable,
               col_description(cl.oid, c.ordinal_position) AS comment
        FROM information_schema.columns c
        JOIN pg_class cl ON cl.relname = c.table_name
        JOIN pg_namespace n ON n.oid = cl.relnamespace
                            AND n.nspname = c.table_schema
        WHERE c.table_schema = %s
        ORDER BY c.table_name, c.ordinal_position
    """, (schema,))
    out: dict[str, list[dict]] = {}
    for table, col, dtype, nullable, comment in cur.fetchall():
        out.setdefault(table, []).append({
            "name": col,
            "type": dtype,
            "description": comment or "",
        })
    return out


def fetch_foreign_keys(cur, schema: str) -> dict[str, list[dict]]:
    """Return {from_table: [{from_col, to_table, to_col}, ...]}."""
    cur.execute("""
        SELECT tc.table_name       AS from_table,
               kcu.column_name     AS from_col,
               ccu.table_name      AS to_table,
               ccu.column_name     AS to_col
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage ccu
          ON ccu.constraint_name = tc.constraint_name
         AND ccu.table_schema = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
          AND tc.table_schema = %s
        ORDER BY from_table
    """, (schema,))
    out: dict[str, list[dict]] = {}
    for from_table, from_col, to_table, to_col in cur.fetchall():
        out.setdefault(from_table, []).append({
            "from_col": from_col,
            "to_table": to_table,
            "to_col": to_col,
        })
    return out


# ---------------------------------------------------------------------------
# builders
# ---------------------------------------------------------------------------
def _alias_for(table: str, used: set[str]) -> str:
    """Generate a short unique alias from a table name."""
    # e.g. order_thirdpartyorder -> otp ; auth_user -> au
    parts = table.split("_")
    base = "".join(p[0] for p in parts) if len(parts) > 1 else table[:2]
    base = base.lower() or "t"
    alias, i = base, 1
    while alias in used:
        i += 1
        alias = f"{base}{i}"
    used.add(alias)
    return alias


def build_relationships(fk_map: dict[str, list[dict]]) -> dict:
    """Build the declarative 'relationships' block from foreign keys.

    Each base table that HAS outgoing FKs gets an entry with named joins.
    Join name defaults to the referenced table (deduplicated).
    """
    relationships = {}
    for base_table, fks in fk_map.items():
        used_aliases = {"o"}          # reserve base alias 'o'
        joins = {}
        name_counts: dict[str, int] = {}
        for fk in fks:
            to_table = fk["to_table"]
            join_name = to_table
            # dedup duplicate join names (two FKs to the same table)
            name_counts[join_name] = name_counts.get(join_name, 0) + 1
            if name_counts[join_name] > 1:
                join_name = f"{join_name}_{name_counts[join_name]}"

            alias = _alias_for(to_table, used_aliases)
            joins[join_name] = {
                "table": to_table,
                "alias": alias,
                "type": "LEFT JOIN",
                "on": f"{alias}.{fk['to_col']} = o.{fk['from_col']}",
            }
        relationships[base_table] = {"alias": "o", "joins": joins}
    return relationships


def build_tables(tables: list[dict], columns: dict[str, list[dict]]) -> list:
    out = []
    for t in tables:
        name = t["table_name"]
        out.append({
            "name": name,
            # keep approx_rows as a HINT so you can spot orphans; remove after edit
            "approx_rows": int(t["approx_rows"]),
            "description": t.get("comment") or "",   # <-- YOU fill/curate
            "keywords": [],                           # <-- YOU fill
            "columns": columns.get(name, []),
        })
    return out


def example_golden_query(relationships: dict) -> dict:
    """A commented-style example golden query for the largest FK'd table."""
    if not relationships:
        return {}
    base = next(iter(relationships))
    rel = relationships[base]
    join_names = list(rel["joins"].keys())[:3]
    return {
        f"pg_{base}_info": {
            "base": base,
            "description": (f"EXAMPLE golden query for {base}. Edit the select "
                            "columns/filters, then use this tool for its domain."),
            "use_joins": join_names,
            "order_by": "o.id DESC",
            "date_column": "",
            "select": {
                "id": "o.id",
                # add curated columns here, e.g. "customer_name": "au.username"
            },
            "filterable": ["id"],
        }
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def generate(schema: str) -> dict:
    with psycopg2.connect(_dsn()) as conn:
        with conn.cursor() as cur:
            tables = fetch_tables(cur, schema)
            columns = fetch_columns(cur, schema)
            fk_map = fetch_foreign_keys(cur, schema)

    relationships = build_relationships(fk_map)
    catalog_tables = build_tables(tables, columns)

    catalog = {
        "schema": schema,
        "relationships": relationships,
        # golden queries: one commented example; you define the real ones
        "golden_queries": example_golden_query(relationships),
        "tables": catalog_tables,
    }
    return catalog


def main():
    p = argparse.ArgumentParser(description="Generate catalog.yaml from a DB")
    p.add_argument("--schema", default="public")
    p.add_argument("--out", default="catalog_draft.yaml")
    args = p.parse_args()

    catalog = generate(args.schema)

    with open(args.out, "w", encoding="utf-8") as f:
        yaml.safe_dump(catalog, f, sort_keys=False, allow_unicode=True,
                       default_flow_style=False, width=100)

    n_tables = len(catalog["tables"])
    n_rel = len(catalog["relationships"])
    orphans = sum(1 for t in catalog["tables"] if t["approx_rows"] == 0)

    print(f"[generate] wrote {args.out}")
    print(f"[generate] tables: {n_tables}  (orphans/empty: {orphans})")
    print(f"[generate] relationships (tables with FKs): {n_rel}")
    print(f"[generate] golden_queries: {list(catalog['golden_queries'])}")
    print("\nNEXT STEPS:")
    print("  1. Delete orphan tables (approx_rows: 0) you don't need.")
    print("  2. Fill in table/column 'description' and 'keywords'.")
    print("  3. Define real golden_queries (curate select columns + filters).")
    print("  4. Remove the 'approx_rows' hints once done.")
    print("  5. Rename to catalog.yaml.")


if __name__ == "__main__":
    main()