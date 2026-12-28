"""Standalone text-to-SQL endpoint using a static dbo.tbl_voting_record schema and prompt v11."""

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

PROMPT_FILE = BACKEND_DIR.parent / "saved_prompts" / "final_origanal_bjp_wings_database_v11.json"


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
def _load_prompt_v11() -> dict:
    """Load prompt v11 from saved_prompts and scope it strictly to dbo.tbl_voting_record."""
    raw = json.loads(PROMPT_FILE.read_text(encoding="utf-8"))
    content = dict(raw["content"])
    table_key = "dbo.tbl_voting_record"
    content["database_instructions"] = (
        "Database: election_demo (Microsoft SQL Server / T-SQL).\n"
        "- Only dbo.tbl_voting_record is available (all voter names, surname, age, sex, contact, house, locality, "
        "part_no, polling_location, family_id, idcard_no, app_id).\n"
        "- Never use any other table such as dbo.tbl_voter_survey, dbo.tbl_voters, or dbo.tbl_booths."
    )
    content["sql_rules"] = "\n".join(
        line for line in content["sql_rules"].splitlines()
        if "tbl_voter_survey" not in line and "is_latest" not in line and "joining voter and survey" not in line
    )
    content["table_descriptions"] = {
        k: v for k, v in content.get("table_descriptions", {}).items() if k == table_key
    }
    content["column_descriptions"] = {
        k: v for k, v in content.get("column_descriptions", {}).items() if k.startswith(f"{table_key}.")
    }
    content["relationship_instructions"] = ""
    content["business_rules"] = (
        "- Use ONLY dbo.tbl_voting_record. Ask for clarification if the question needs fields not in this table.\n"
        "- Treat every question as standalone."
    )
    content["examples"] = [
        ex for ex in content.get("examples", []) if "tbl_voter_survey" not in ex.get("sql", "")
    ]
    return content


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

    result = nl2sql_service.generate_sql(
        conn=None,
        model=model,
        content=_load_prompt_v11(),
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
