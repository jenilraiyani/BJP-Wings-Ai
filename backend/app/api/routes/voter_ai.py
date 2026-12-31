"""Standalone text-to-SQL endpoint using static bjp_wing_rajkot schema (11 views + 8 tables) and prompt v1."""

import json
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter
from pydantic import StringConstraints
from sqlalchemy import select

from app.api.deps import Db
from app.api.schemas import Body
from app.core.config import BACKEND_DIR
from app.core.errors import AppError
from app.database.models import ModelConfig
from app.services import nl2sql_service

router = APIRouter(tags=["Voter AI"])

SCHEMA_FILE = BACKEND_DIR.parent / "saved_prompts" / "bjp_wing_rajkot_schema.json"
PROMPT_FILE = BACKEND_DIR.parent / "saved_prompts" / "bjp_wing_rajkot_v1.json"


@lru_cache
def _load_schema() -> dict:
    """Load the static bjp_wing_rajkot schema (11 ai_* views + 8 lookup tables)."""
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


@lru_cache
def _load_prompt() -> dict:
    """Load the bjp_wing_rajkot prompt v1 from saved_prompts."""
    raw = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))
    return dict(raw["content"])


class VoterAiIn(Body):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=4_000)]
    model_id: int | None = None  # defaults to the currently active model


@router.post("/voter_ai")
def voter_ai(body: VoterAiIn, db: Db):
    """Generate and validate T-SQL for bjp_wing_rajkot without needing a database connection."""
    if body.model_id is not None:
        model = db.get(ModelConfig, body.model_id)
        if model is None:
            raise AppError("Model not found.", 404, "not_found")
    else:
        model = db.scalar(select(ModelConfig).where(ModelConfig.is_active).order_by(ModelConfig.id))
        if model is None:
            raise AppError("No model is active. Add one in Model Manager and activate it.", 409, "no_model")

    result = nl2sql_service.generate_sql(
        conn=None,
        model=model,
        content=_load_prompt(),
        question=body.text,
        schema=_load_schema(),
    )
    validation = result["validation"]
    return {
        "sql": result["sql"],
        "status": result["status"],
        "valid": bool(validation and validation["valid"]),
        "model": model.name,
        "generation_ms": result["generation_ms"],
        "error": result["error"],
        "clarification": result["clarification"],
        "validation_errors": validation["errors"] if validation else [],
    }
