"""Standalone text-to-SQL endpoint using a static dbo.tbl_voting_record schema and prompt v13."""

import json
import re
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter
from pydantic import StringConstraints
from sqlalchemy import select

from app.ai.model_registry import get_provider
from app.api.deps import Db
from app.api.schemas import Body
from app.core.config import BACKEND_DIR
from app.core.errors import AppError, ProviderError
from app.database.models import ModelConfig
from app.services import nl2sql_service

router = APIRouter(tags=["Voter AI"])

PROMPT_FILE = BACKEND_DIR.parent / "saved_prompts" / "final_origanal_bjp_wings_database_v13.json"

_THINK = re.compile(r"<think>.*?</think>", re.S)
_GUJLISH_WORDS = {
    "ketla", "ketli", "ketlu", "apo", "aapo", "aap", "batavo", "lavo", "hoy", "hoi", "che", "chhe",
    "vadhare", "vadhu", "sauthi", "mota", "moti", "ochhu", "ochhi", "nana", "nani", "bhag", "naam", "nam",
    "atak", "umar", "nathi", "pase", "badha", "thi", "sudhi", "jeni", "jeno", "jena", "jene", "pita",
    "vada", "vala", "eva", "pachal", "aaju", "baju", "vistar", "purush", "mahila", "stri", "bhai", "ben",
    "ganatri", "sankhya", "kon", "repat", "darek",
}
_TRANSLATE_PROMPT = (
    "Translate this Gujarati, Gujlish (Roman Gujarati), or Hindi voter database question into one clear, "
    "simple English sentence. Keep names, surnames, EPIC IDs, mobile numbers, booth numbers, ages, and "
    "place/area names EXACTLY as written (do not invent or drop any filter). "
    "Meanings: booth/bhag=booth, ketla=count/how many, sauthi vadhare/vadhu=most/highest, repeat=repeated, "
    "mobile no=mobile number, atak=surname, umar=age, nathi=not/missing, thi X sudhi=from X to, "
    "pase/aaju baju=near, badha=all. Reply with ONLY the English sentence and nothing else."
)


def _needs_translation(text: str) -> bool:
    if any("\u0900" <= ch <= "\u097f" or "\u0a80" <= ch <= "\u0aff" for ch in text):
        return True
    words = set(re.findall(r"[a-z]+", text.lower()))
    return bool(words & _GUJLISH_WORDS)


def _translate_to_english(model: ModelConfig, text: str) -> str:
    """Translate Gujarati/Gujlish/Hindi text to English using the active model; fall back cleanly on error."""
    provider = get_provider(model)
    if provider.question_only:
        return ""
    try:
        raw = provider.generate([
            {"role": "system", "content": _TRANSLATE_PROMPT},
            {"role": "user", "content": text},
        ])
    except ProviderError:
        return ""
    cleaned = _THINK.sub("", raw).strip().strip('"').strip("'").strip()
    return cleaned if len(cleaned) >= 2 else ""


def _col(name: str, col_type: str, nullable: bool = True, primary_key: bool = False) -> dict:
    return {
        "name": name,
        "type": col_type,
        "nullable": nullable,
        "primary_key": primary_key,
        "description": "",
        "selected": True,
    }


VOTING_RECORD_SCHEMA: dict = {
    "database": "election_demo",
    "db_type": "mssql",
    "default_schema": "dbo",
    "tables": [
        {
            "key": "dbo.tbl_voting_record",
            "schema": "dbo",
            "name": "tbl_voting_record",
            "kind": "table",
            "description": "",
            "selected": True,
            "columns": [
                _col("id", "BIGINT", nullable=False, primary_key=True),
                _col("ac_no", "INTEGER", nullable=False),
                _col("part_no", "INTEGER", nullable=False),
                _col("slnoinpart", "INTEGER", nullable=False),
                _col("house_no", "NVARCHAR(1000)"),
                _col("eng_house_no", "NVARCHAR(1000)"),
                _col("localityid", "NVARCHAR"),
                _col("eng_localityid", "NVARCHAR"),
                _col("f_name", "NVARCHAR(1000)"),
                _col("eng_f_name", "NVARCHAR(1000)"),
                _col("f_surname", "NVARCHAR(1000)"),
                _col("f_eng_surname", "NVARCHAR(1000)"),
                _col("m_name", "NVARCHAR(1000)"),
                _col("eng_m_name", "NVARCHAR(1000)"),
                _col("surname", "NVARCHAR(1000)"),
                _col("eng_surname", "NVARCHAR(1000)"),
                _col("idcard_no", "NVARCHAR(50)"),
                _col("sex", "NVARCHAR(50)"),
                _col("age", "NVARCHAR(50)"),
                _col("contact_no", "NVARCHAR(50)"),
                _col("polling_location", "NVARCHAR"),
                _col("eng_polling_location", "NVARCHAR"),
                _col("family_id", "BIGINT"),
                _col("app_id", "INTEGER", nullable=False),
            ],
            "primary_key": ["id"],
            "foreign_keys": [],
            "unique_constraints": [],
            "indexes": [],
        }
    ],
}


@lru_cache
def _load_prompt() -> dict:
    """Load prompt v13 from saved_prompts directly (already scoped to dbo.tbl_voting_record)."""
    raw = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))
    return dict(raw["content"])


class VoterAiIn(Body):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=4_000)]
    model_id: int | None = None  # defaults to the currently active model


@router.post("/voter_ai")
def voter_ai(body: VoterAiIn, db: Db):
    """Generate and validate T-SQL for dbo.tbl_voting_record without needing a database connection."""
    if body.model_id is not None:
        model = db.get(ModelConfig, body.model_id)
        if model is None:
            raise AppError("Model not found.", 404, "not_found")
    else:
        model = db.scalar(select(ModelConfig).where(ModelConfig.is_active).order_by(ModelConfig.id))
        if model is None:
            raise AppError("No model is active. Add one in Model Manager and activate it.", 409, "no_model")

    translated_text = _translate_to_english(model, body.text) if _needs_translation(body.text) else ""
    question = translated_text or body.text

    result = nl2sql_service.generate_sql(
        conn=None,
        model=model,
        content=_load_prompt(),
        question=question,
        schema=VOTING_RECORD_SCHEMA,
    )
    validation = result["validation"]
    return {
        "sql": result["sql"],
        "status": result["status"],
        "valid": bool(validation and validation["valid"]),
        "translated_text": translated_text,
        "model": model.name,
        "generation_ms": result["generation_ms"],
        "error": result["error"],
        "clarification": result["clarification"],
        "validation_errors": validation["errors"] if validation else [],
    }
