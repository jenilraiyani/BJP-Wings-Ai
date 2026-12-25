from fastapi import APIRouter

from app.api.deps import CurrentProject, Db, active_prompt, owned, resolve_model
from app.api.routes.history import history_out
from app.api.schemas import ExecuteIn, GenerateIn, HistoryOut
from app.core.errors import AppError
from app.database.models import Connection, QueryHistory, utcnow
from app.services import nl2sql_service, prompt_service
from app.services.database_service import execute_read_only
from app.services.schema_service import annotated_schema
from app.services.validation_service import validate_sql

router = APIRouter(prefix="/projects/{project_id}/query", tags=["Query"])
MAX_HISTORY_TURNS = 5


@router.post("/generate", response_model=HistoryOut)
def generate(body: GenerateIn, project: CurrentProject, db: Db):
    """Generate and validate SQL. The SQL is not executed."""
    conn = owned(db, Connection, body.connection_id, project, "Connection")
    model = resolve_model(db, project, body.model_id)
    history: list[QueryHistory] = []
    wanted_ids = list(dict.fromkeys(body.history_ids)) if body.history_ids else (
        [body.previous_id] if body.previous_id else []
    )
    for hid in wanted_ids:
        entry = owned(db, QueryHistory, hid, project, "Previous question")
        if entry.connection_id == conn.id and (entry.clarification or entry.sql):
            history.append(entry)
    history = history[-MAX_HISTORY_TURNS:]
    prompt = active_prompt(db, conn.id)
    content = prompt_service.get_version(db, prompt).content if prompt else prompt_service.STARTER_CONTENT

    result = nl2sql_service.generate_sql(conn, model, content, body.question, history=history)
    result.pop("context")
    row = QueryHistory(
        project_id=project.id, connection_id=conn.id, model_id=model.id, prompt_id=prompt.id if prompt else None,
        connection_name=conn.name, db_type=conn.db_type, model_label=model.name,
        prompt_name=prompt.name if prompt else "Built-in starter",
        prompt_version=prompt.current_version if prompt else None, question=body.question, **result)
    db.add(row)
    db.commit()
    return history_out(row)


@router.post("/execute", tags=["Execution"])
def execute(body: ExecuteIn, project: CurrentProject, db: Db):
    """Run one validated SELECT on a read-only session. Requires confirm=true."""
    if not body.confirm:
        raise AppError("Confirm the query before running it.", 428, "confirmation_required")
    conn = owned(db, Connection, body.connection_id, project, "Connection")
    history = owned(db, QueryHistory, body.history_id, project, "Query") if body.history_id else None
    report = validate_sql(body.sql, annotated_schema(conn))
    if not report["valid"]:
        raise AppError("This query did not pass validation, so it was not run.", 422, "invalid_sql", report["errors"])
    try:
        result = execute_read_only(conn, report["normalized_sql"], body.max_rows)
    except AppError as exc:
        _record(db, history, {"ok": False, "error": exc.message})
        raise
    _record(db, history, {"ok": True, "row_count": result["row_count"], "truncated": result["truncated"],
                          "elapsed_ms": result["elapsed_ms"], "columns": result["columns"]})
    return {**result, "executed_sql": report["normalized_sql"]}


def _record(db, history: QueryHistory | None, outcome: dict) -> None:
    if history:
        history.execution = {**outcome, "at": utcnow().isoformat()}
        db.commit()
