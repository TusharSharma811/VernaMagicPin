from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from engine import decide_actions_for_tick, respond_to_reply
from store import ContextStore


ALLOWED_SCOPES = {"category", "merchant", "customer", "trigger"}
MAX_CONTEXT_BYTES = 500_000

app = FastAPI()
STORE = ContextStore()
START_TIME = time.time()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class ContextBody(BaseModel):
    scope: str
    context_id: str
    version: int
    payload: Dict[str, Any]
    delivered_at: str


class TickBody(BaseModel):
    now: str
    available_triggers: List[str] = Field(default_factory=list)


class ReplyBody(BaseModel):
    conversation_id: str
    merchant_id: Optional[str] = None
    customer_id: Optional[str] = None
    from_role: str
    message: str
    received_at: str
    turn_number: int


@app.get("/v1/healthz")
async def healthz() -> Dict[str, Any]:
    return {
        "status": "ok",
        "uptime_seconds": int(time.time() - START_TIME),
        "contexts_loaded": STORE.counts(),
    }


@app.get("/v1/metadata")
async def metadata() -> Dict[str, Any]:
    return {
        "team_name": os.getenv("TEAM_NAME", "MagicPin Hackathon"),
        "team_members": os.getenv("TEAM_MEMBERS", "").split(",") if os.getenv("TEAM_MEMBERS") else [],
        "model": os.getenv("MODEL_NAME", "deterministic-rules"),
        "approach": os.getenv("APPROACH", "rule-based composer with context grounding"),
        "contact_email": os.getenv("CONTACT_EMAIL", ""),
        "version": os.getenv("APP_VERSION", "0.1.0"),
        "submitted_at": os.getenv("SUBMITTED_AT", utc_now_iso()),
    }


@app.post("/v1/context")
async def push_context(body: ContextBody, request: Request):
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_CONTEXT_BYTES:
        return JSONResponse(
            status_code=413,
            content={"accepted": False, "reason": "payload_too_large", "max_bytes": MAX_CONTEXT_BYTES},
        )
    if body.scope not in ALLOWED_SCOPES:
        return JSONResponse(
            status_code=400,
            content={"accepted": False, "reason": "invalid_scope", "details": body.scope},
        )

    accepted, current_version = STORE.put_context(body.scope, body.context_id, body.version, body.payload)
    if not accepted:
        return JSONResponse(
            status_code=409,
            content={"accepted": False, "reason": "stale_version", "current_version": current_version},
        )

    return {
        "accepted": True,
        "ack_id": f"ack_{body.context_id}_v{body.version}",
        "stored_at": utc_now_iso(),
    }


@app.post("/v1/tick")
async def tick(body: TickBody) -> Dict[str, Any]:
    actions = decide_actions_for_tick(STORE, body.now, body.available_triggers)
    return {"actions": actions}


@app.post("/v1/reply")
async def reply(body: ReplyBody) -> Dict[str, Any]:
    response = respond_to_reply(STORE, body.dict())
    return response
