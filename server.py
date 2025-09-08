"""
Supply Planner MCP Server — KISS, production-ready for ChatGPT Custom Connector (Replit)

• Implements REQUIRED MCP tools: `search` and `fetch` (correct shapes).
• Bridges your two business actions via `search`/`fetch`:
    - Run SQL against Postgres with queries prefixed by:   sql: SELECT ...
    - Create a purchasing rule with payloads prefixed by:   rule: { ...json... }
• Stores SQL results transiently (in‑memory) addressable by id (query/<uuid>).
• Fetches rules by id (rule/<uuid>) from Postgres.
• Minimal logging, health, and env‑based config. No SQL enforcement in v1.

Run on Replit (or any host) using Streamable HTTP transport. After deploy, use
that single URL as your ChatGPT Custom MCP connector endpoint.
"""

from __future__ import annotations

import os
import json
import uuid
import time
import logging
from typing import Any, Dict, List, Optional

import psycopg
from psycopg_pool import ConnectionPool

# === MCP server (FastMCP / Python MCP SDK) ===
try:
    from mcp.server.fastmcp import FastMCP
except Exception:
    # Back-compat alias if package name differs
    from fastmcp import FastMCP  # type: ignore

# ----------------------------
# Configuration (env vars)
# ----------------------------
APP_NAME = os.getenv("APP_NAME", "Supply Planner MCP")
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")

DB_DSN = os.getenv("DB_DSN", "")  # e.g., postgres://user:pass@host:5432/db

# Optional pretty title base and URL base for citations (doesn't need to be real)
TITLE_BASE = os.getenv("TITLE_BASE", "Supply Planner")
URL_BASE = os.getenv("URL_BASE", "https://supply-planner.mcp.local")

LOG_LEVEL = os.getenv("APP_LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)sZ - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logging.Formatter.converter = time.gmtime
log = logging.getLogger(APP_NAME)

# ----------------------------
# Database pool (psycopg / v3)
# ----------------------------
if not DB_DSN:
    log.warning("DB_DSN is empty — rule fetch/insert and SQL will fail until set.")

_pool: Optional[ConnectionPool] = None
try:
    if DB_DSN:
        # Fast fail on boot so connector creation surfaces problems early
        _pool = ConnectionPool(conninfo=DB_DSN, min_size=1, max_size=5)
        with _pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        log.info("DB pool ready")
except Exception as e:
    log.exception("FATAL: DB init failed: %s", e)
    _pool = None


def run_sql(sql: str) -> List[Dict[str, Any]]:
    """Execute raw SQL and return rows as list[dict]. v1 has NO enforcement."""
    if not _pool:
        raise RuntimeError("Database not configured")
    try:
        from psycopg.rows import dict_row
        with _pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql)
                rows = cur.fetchall()
                return [dict(r) for r in rows]
    except Exception as e:
        # Raise — `search` will catch and surface as a result item
        raise RuntimeError(f"Database error: {e}")


def save_rule(raw_text: str, condition: str, action: str, parameters: Dict[str, Any]) -> str:
    """Insert a rule and return its UUID string."""
    if not _pool:
        raise RuntimeError("Database not configured")
    new_id = str(uuid.uuid4())
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        with _pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO rules (rule_id, raw_text, condition, action, parameters, priority, created_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, NOW(), NOW())
                    """,
                    (new_id, raw_text, condition, action, json.dumps(parameters), 0),
                )
                conn.commit()
        return new_id
    except Exception as e:
        raise RuntimeError(f"Database error: {e}")


def load_rule(rule_id: str) -> Dict[str, Any]:
    """Load a rule record by id (dict)."""
    if not _pool:
        raise RuntimeError("Database not configured")
    try:
        from psycopg.rows import dict_row
        with _pool.connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT * FROM rules WHERE rule_id = %s", (rule_id,))
                row = cur.fetchone()
                if not row:
                    raise KeyError(f"Rule not found: {rule_id}")
                return dict(row)
    except Exception as e:
        raise RuntimeError(f"Database error: {e}")

# ----------------------------
# Transient store for query results (fetchable by id)
# ----------------------------
QUERY_RESULTS: Dict[str, Dict[str, Any]] = {}
QUERY_TTL_SECONDS = int(os.getenv("QUERY_TTL_SECONDS", "900"))  # 15 minutes


def _store_query_result(rows: List[Dict[str, Any]]) -> str:
    qid = f"query/{uuid.uuid4()}"
    QUERY_RESULTS[qid] = {
        "rows": rows,
        "ts": time.time(),
    }
    return qid


def _cleanup_query_results():
    now = time.time()
    old = [k for k, v in QUERY_RESULTS.items() if now - v.get("ts", 0) > QUERY_TTL_SECONDS]
    for k in old:
        QUERY_RESULTS.pop(k, None)

# ----------------------------
# MCP server
# ----------------------------
mcp = FastMCP(APP_NAME)


@mcp.tool()
def search(query: str) -> str:
    """
    REQUIRED BY CHATGPT CONNECTOR.
    Contract: return a *single* content item of type=text whose text is a JSON-encoded string:
      {"results":[{"id":"...","title":"...","url":"..."}]}

    Bridge logic (KISS):
      • If query starts with "sql:", execute and return one synthetic result pointing to fetchable id.
      • If query starts with "rule:", parse JSON, save rule, return one result with the rule id.
      • Otherwise, return empty results (let the model ask again with the right prefix).
    """
    _cleanup_query_results()

    query = (query or "").strip()
    try:
        if query.lower().startswith("sql:"):
            sql = query[4:].strip()
            rows = run_sql(sql)
            qid = _store_query_result(rows)
            title = f"{TITLE_BASE}: SQL query result ({len(rows)} rows)"
            url = f"{URL_BASE}/{qid}"
            payload = {"results": [{"id": qid, "title": title, "url": url}]}
            return json.dumps(payload)

        if query.lower().startswith("rule:"):
            # The remainder must be a JSON object with raw_text, condition, action, parameters
            obj = json.loads(query[5:].strip())
            rid = save_rule(
                raw_text=obj["raw_text"],
                condition=obj["condition"],
                action=obj["action"],
                parameters=obj.get("parameters", {}),
            )
            title = f"{TITLE_BASE}: Rule created ({rid})"
            url = f"{URL_BASE}/rule/{rid}"
            payload = {"results": [{"id": f"rule/{rid}", "title": title, "url": url}]}
            return json.dumps(payload)

        # Fallback: empty results (model can reformulate with prefixes)
        return json.dumps({"results": []})

    except Exception as e:
        # Still return a well-formed results list with an error item
        err_id = f"error/{uuid.uuid4()}"
        payload = {"results": [{"id": err_id, "title": f"Error: {e}", "url": f"{URL_BASE}/error"}]}
        return json.dumps(payload)


@mcp.tool()
def fetch(id: str) -> str:
    """
    REQUIRED BY CHATGPT CONNECTOR.
    Contract: return a *single* content item of type=text whose text is a JSON-encoded string:
      {"id":"...","title":"...","text":"full text...","url":"...","metadata":{...}}
    """
    try:
        if id.startswith("query/"):
            item = QUERY_RESULTS.get(id)
            if not item:
                raise KeyError("Query result expired or not found")
            rows: List[Dict[str, Any]] = item["rows"]

            # Render a simple TSV preview + JSON for the model
            if rows:
                cols = list(rows[0].keys())
                tsv_lines = ["\t".join(cols)]
                for r in rows[:200]:
                    tsv_lines.append("\t".join(str(r.get(c, "")) for c in cols))
                tsv = "\n".join(tsv_lines)
            else:
                tsv = "<no rows>"

            body = (
                "# Query Result (preview)\n\n" +
                tsv +
                "\n\n# JSON\n" + json.dumps(rows, ensure_ascii=False)
            )
            doc = {
                "id": id,
                "title": f"{TITLE_BASE}: SQL query result",
                "text": body,
                "url": f"{URL_BASE}/{id}",
                "metadata": {"source": "postgres", "rows": len(rows)},
            }
            return json.dumps(doc)

        if id.startswith("rule/"):
            rid = id.split("/", 1)[1]
            rule = load_rule(rid)
            doc = {
                "id": id,
                "title": f"{TITLE_BASE}: Rule {rid}",
                "text": json.dumps(rule, ensure_ascii=False),
                "url": f"{URL_BASE}/{id}",
                "metadata": {"source": "rules"},
            }
            return json.dumps(doc)

        # Unknown id kind
        doc = {
            "id": id,
            "title": f"{TITLE_BASE}: Unknown id",
            "text": "Not found",
            "url": f"{URL_BASE}/{id}",
            "metadata": {"source": "unknown"},
        }
        return json.dumps(doc)

    except Exception as e:
        doc = {
            "id": id,
            "title": f"{TITLE_BASE}: Error",
            "text": f"Error fetching '{id}': {e}",
            "url": f"{URL_BASE}/{id}",
            "metadata": {"source": "error"},
        }
        return json.dumps(doc)


# Optional: simple resources to help models discover schema (not required by ChatGPT)
SCHEMA_OVERVIEW = (
    "Tables:\n"
    "- inventory(product_id, products_parent_id, manufacturer, category, name, model, weight,\n"
    "  products_price, wholesale_price, products_cost, special_product, purchase_order_price, markup,\n"
    "  quantity_in_stock, years_in_stock, reorder, reorder_qty, purchased, date_added, total_value,\n"
    "  price_last_modified, customer_groups, box_size, products_status, products_description,\n"
    "  permalink, picking_no, sheet_size, is_gift_carrot, sale_with_zero_qty)\n"
    "- orders(order_id, customer_id, city, country, date_purchased, order_status, total)\n"
    "- order_items(order_id, product_id, product_name, product_qty, product_price)\n"
)

@mcp.resource("schema://overview")
def schema_overview() -> str:
    return SCHEMA_OVERVIEW


if __name__ == "__main__":
    # Start the MCP server over Streamable HTTP (single URL). On Replit, you'll
    # get a public URL via the chainlink icon. Use THAT URL in ChatGPT Connectors.
    # If you prefer SSE, replace transport with "sse" and ensure the URL ends with /sse
    log.info("Starting MCP server '%s' v%s", APP_NAME, APP_VERSION)
    mcp.run(transport="streamable-http")
