from fastapi import APIRouter, Body

from app.api.deps import CurrentProject, Db, owned
from app.api.schemas import AnnotationsIn
from app.core.errors import AppError
from app.database.models import Connection
from app.services import schema_service

router = APIRouter(prefix="/projects/{project_id}/connections/{connection_id}/schema", tags=["Schema"])


@router.get("")
def get_schema(connection_id: int, project: CurrentProject, db: Db):
    return schema_service.annotated_schema(owned(db, Connection, connection_id, project, "Connection"))


@router.post("/refresh")
def refresh(connection_id: int, project: CurrentProject, db: Db):
    """Read the catalogue from the live database. Descriptions and selections are kept."""
    conn = owned(db, Connection, connection_id, project, "Connection")
    try:
        schema_service.refresh_schema(conn)
    except AppError as exc:
        conn.status, conn.status_message = "failed", exc.message
        db.commit()
        raise
    db.commit()
    return schema_service.annotated_schema(conn)


@router.patch("/annotations")
def annotate(connection_id: int, body: AnnotationsIn, project: CurrentProject, db: Db):
    conn = owned(db, Connection, connection_id, project, "Connection")
    schema_service.annotate(conn, [c.model_dump() for c in body.changes])
    db.commit()
    return schema_service.annotated_schema(conn)


@router.get("/export")
def export(connection_id: int, project: CurrentProject, db: Db):
    data = schema_service.annotated_schema(owned(db, Connection, connection_id, project, "Connection"))
    return {"format": "querycraft-schema-1", **data}


@router.post("/import")
def import_(connection_id: int, project: CurrentProject, db: Db, payload: dict = Body()):
    conn = owned(db, Connection, connection_id, project, "Connection")
    schema_service.import_schema(conn, payload)
    db.commit()
    return schema_service.annotated_schema(conn)
