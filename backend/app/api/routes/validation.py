from fastapi import APIRouter

from app.api.deps import CurrentProject, Db, owned
from app.api.schemas import ValidateIn
from app.database.models import Connection, QueryHistory
from app.services.schema_service import annotated_schema
from app.services.validation_service import validate_sql

router = APIRouter(prefix="/projects/{project_id}/query", tags=["Validation"])


@router.post("/validate")
def validate(body: ValidateIn, project: CurrentProject, db: Db):
    """Check SQL. With history_id, store the edited SQL and its report on that entry."""
    conn = owned(db, Connection, body.connection_id, project, "Connection")
    report = validate_sql(body.sql, annotated_schema(conn))
    if body.history_id:
        row = owned(db, QueryHistory, body.history_id, project, "Query")
        if row.sql.strip() != body.sql:
            row.sql, row.edited, row.execution = body.sql, True, None
        row.validation = report
        row.status = "valid" if report["valid"] else "invalid"
        db.commit()
    return report
