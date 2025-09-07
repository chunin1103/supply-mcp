# tools.py
import uuid
import json
from datetime import datetime, timezone
from psycopg.rows import dict_row
from db import get_db_connection

def query_db(sql: str):
    """
    Runs the provided SQL on Postgres and returns rows or an error.
    Adapted from your original execute_query function.
    
    NOTE: As per the v1 PRD, this function does NOT enforce SQL rules
    (e.g., SELECT-only).
    """
    try:
        with get_db_connection() as conn:
            # `dict_row` makes the cursor return dictionaries (like {col: val})
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql)
                # fetchall() returns a list of dicts, which is JSON-friendly
                results = cur.fetchall()
                return results
    except Exception as e:
        # Per the PRD, return a clear error message
        print(f"Database Error: {e}") 
        return {"status": "error", "message": f"Database error: {e}"}

def query_db(sql: str):
    """
    Runs the provided SQL on Postgres and returns rows or an error.
    """
    try:
        with get_db_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql)
                results = cur.fetchall()
                return results
    except Exception as e:
        print(f"Database Error: {e}") 
        return {"status": "error", "message": f"Database error: {e}"}

def store_rule(raw_text: str, condition: str, action: str, parameters: dict):
    """
    Saves a new purchasing rule to the database.
    """
    new_id = uuid.uuid4()
    # Get the current time once to use for both created_at and updated_at
    now = datetime.now(timezone.utc)
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                # FINAL FIX: Added the 'updated_at' column.
                cur.execute(
                    """
                    INSERT INTO rules (rule_id, raw_text, condition, action, parameters, priority, created_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    # FINAL FIX: Added the timestamp for 'updated_at'.
                    (
                        new_id,
                        raw_text,
                        condition,
                        action,
                        json.dumps(parameters),
                        0,   # Default priority
                        now, # created_at timestamp
                        now  # updated_at timestamp
                    )
                )
                conn.commit()
        
        return {"rule_id": str(new_id), "status": "success"}
    
    except Exception as e:
        print(f"Database Error: {e}")
        return {"status": "error", "message": f"Database error: {e}"}