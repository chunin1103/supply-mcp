# main.py
import time
import logging
from fastapi import FastAPI, Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import List, Dict, Any

from config import settings
from db import check_db_connection
import tools

# --- Logging Configuration ---
# Sets up basic logging to print to the console.
logging.basicConfig(
    level=settings.APP_LOG_LEVEL.upper(),
    format='%(asctime)sZ - %(message)s',
    datefmt='%Y-%m-%dT%H:%M:%S'
)
# Add a custom time formatter to show UTC
logging.Formatter.converter = time.gmtime
logger = logging.getLogger(__name__)


# -- Pydantic Models for API contract --
class QueryDbRequest(BaseModel):
    sql: str

class StoreRuleRequest(BaseModel):
    raw_text: str
    condition: str
    action: str
    parameters: Dict[str, Any]

class StoreRuleResponse(BaseModel):
    rule_id: str
    status: str = "success"

class ErrorResponse(BaseModel):
    status: str = "error"
    message: str


# -- App Setup --
app = FastAPI(
    title="Supply Planner MCP Connector",
    version=settings.APP_VERSION
)


# --- Middleware for Logging ---
@app.middleware("http")
async def log_tool_calls(request: Request, call_next):
    """
    This middleware logs key details for any request made to a tool endpoint.
    """
    start_time = time.time()
    
    response = await call_next(request)
    
    duration_ms = (time.time() - start_time) * 1000

    # We only want to log calls to the /tools/ endpoints
    if request.url.path.startswith("/tools/"):
        tool_name = request.url.path.split("/")[-1]
        result = "success" if 200 <= response.status_code < 300 else "error"
        
        # Log in a simple, structured key=value format
        logger.info(
            f"tool_name={tool_name} result={result} status_code={response.status_code} duration_ms={duration_ms:.2f}"
        )

    return response


# -- Auth --
auth_scheme = HTTPBearer()

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(auth_scheme)):
    """
    Dependency to verify the Bearer token against the one in settings.
    """
    if credentials.credentials != settings.AUTH_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"status": "error", "message": "Unauthorized"}
        )
    return credentials

# -- Endpoints --
@app.get("/health")
def read_health():
    """
    Health check endpoint. Checks DB connection.
    """
    db_ok, db_msg = check_db_connection()
    if not db_ok:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "error", "message": f"Database connection failed: {db_msg}"}
        )
    return {"status": "ok", "database_status": "ok"}


@app.get("/version")
def read_version():
    """
    Version endpoint.
    """
    return {"version": settings.APP_VERSION}


@app.post(
    "/tools/query_db",
    dependencies=[Depends(verify_token)],
    response_model=List[Dict[str, Any]],
    responses={400: {"model": ErrorResponse}}
)
def run_query(request_body: QueryDbRequest):
    """
    Tool endpoint to run a SQL query.
    """
    result = tools.query_db(sql=request_body.sql)
    
    if isinstance(result, dict) and result.get("status") == "error":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result
        )
        
    return result


@app.post(
    "/tools/store_rule",
    dependencies=[Depends(verify_token)],
    response_model=StoreRuleResponse,
    responses={400: {"model": ErrorResponse}}
)
def create_rule(request_body: StoreRuleRequest):
    """
    Tool endpoint to save a new purchasing rule.
    """
    result = tools.store_rule(
        raw_text=request_body.raw_text,
        condition=request_body.condition,
        action=request_body.action,
        parameters=request_body.parameters
    )

    if isinstance(result, dict) and result.get("status") == "error":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result
        )

    return result