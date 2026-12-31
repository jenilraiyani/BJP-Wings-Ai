"""Standalone text-to-SQL endpoint using static dbo.tbl_voting_record + dbo.tbl_voter_survey schema and prompt v14."""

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

PROMPT_FILE = BACKEND_DIR.parent / "saved_prompts" / "final_origanal_bjp_wings_database_v14.json"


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
        },
        {
            "key": "dbo.tbl_voter_survey",
            "schema": "dbo",
            "name": "tbl_voter_survey",
            "kind": "table",
            "description": "",
            "selected": True,
            "columns": [
                _col("survey_id", "INTEGER", nullable=False, primary_key=True),
                _col("app_id", "INTEGER", nullable=False),
                _col("voter_idcard", "VARCHAR(30)", nullable=False),
                _col("booth_no", "INTEGER"),
                _col("survey_by", "INTEGER", nullable=False),
                _col("survey_by_designation", "VARCHAR(30)", nullable=False),
                _col("survey_date", "DATETIME", nullable=False),
                _col("voter_available", "BIT", nullable=False),
                _col("not_available_reason", "VARCHAR(50)"),
                _col("not_available_note", "NVARCHAR(500)"),
                _col("contact_no", "VARCHAR(20)"),
                _col("voter_status", "VARCHAR(20)"),
                _col("note", "NVARCHAR"),
                _col("visit_count", "INTEGER", nullable=False),
                _col("is_latest", "BIT", nullable=False),
                _col("lat_long", "VARCHAR(200)"),
                _col("visit_location", "NVARCHAR(500)"),
                _col("status", "BIT", nullable=False),
                _col("create_date", "DATETIME", nullable=False),
            ],
            "primary_key": ["survey_id"],
            "foreign_keys": [],
            "unique_constraints": [],
            "indexes": [],
        },
    ],
}


@lru_cache
def _load_prompt() -> dict:
    """Load prompt v14 from saved_prompts directly (scoped to dbo.tbl_voting_record and dbo.tbl_voter_survey)."""
    raw = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))
    return dict(raw["content"])


class VoterAiIn(Body):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=4_000)]
    model_id: int | None = None  # defaults to the currently active model


@router.post("/voter_ai")
def voter_ai(body: VoterAiIn, db: Db):
    """Generate and validate T-SQL for dbo.tbl_voting_record and dbo.tbl_voter_survey without a database connection."""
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
        schema=VOTING_RECORD_SCHEMA,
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
