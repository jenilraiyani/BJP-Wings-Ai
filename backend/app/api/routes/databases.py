from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentProject, Db, commit_unique, owned
from app.api.schemas import ConnectionIn, ConnectionOut, ConnectionTestIn
from app.core.security import encrypt
from app.database.models import Connection
from app.services import database_service

router = APIRouter(prefix="/projects/{project_id}/connections", tags=["Database connections"])
DUPLICATE = "This project already has a connection with that name."
IDENTITY = ("db_type", "host", "port", "database")


def connection_out(conn: Connection) -> ConnectionOut:
    out = ConnectionOut.model_validate(conn)
    out.has_password = bool(conn.password_enc)
    out.table_count = len((conn.schema_data or {}).get("tables", []))
    return out


def _values(body: ConnectionIn) -> dict:
    return body.model_dump(exclude={"password", "connection_id"})


@router.get("", response_model=list[ConnectionOut])
def list_connections(project: CurrentProject, db: Db):
    rows = db.scalars(select(Connection).where(Connection.project_id == project.id).order_by(Connection.name))
    return [connection_out(c) for c in rows]


@router.post("", response_model=ConnectionOut, status_code=201)
def create_connection(body: ConnectionIn, project: CurrentProject, db: Db):
    conn = Connection(project_id=project.id, password_enc=encrypt(body.password), annotations={}, **_values(body))
    db.add(conn)
    commit_unique(db, DUPLICATE)
    return connection_out(conn)


@router.post("/test")
def test_unsaved(body: ConnectionTestIn, project: CurrentProject, db: Db):
    """Test form values without saving them."""
    stored = None
    if body.connection_id and body.password is None:
        saved = owned(db, Connection, body.connection_id, project, "Connection")
        # A stored password is only sent to the server it was saved for.
        if (saved.db_type, saved.host, saved.port) == (body.db_type, body.host, body.port):
            stored = saved.password_enc
    conn = Connection(password_enc=stored or encrypt(body.password), **_values(body))
    return database_service.test_connection(conn)


@router.put("/{connection_id}", response_model=ConnectionOut)
def update_connection(connection_id: int, body: ConnectionIn, project: CurrentProject, db: Db):
    conn = owned(db, Connection, connection_id, project, "Connection")
    before = [getattr(conn, f) for f in IDENTITY]
    server_before = (conn.db_type, conn.host, conn.port)
    for field, value in _values(body).items():
        setattr(conn, field, value)
    if body.password is not None:
        conn.password_enc = encrypt(body.password)
    elif server_before != (conn.db_type, conn.host, conn.port):
        conn.password_enc = None  # never reuse a password against a different server
    if before != [getattr(conn, f) for f in IDENTITY]:
        conn.schema_data = conn.schema_synced_at = None  # it described another database
    conn.status, conn.status_message = "untested", ""
    commit_unique(db, DUPLICATE)
    return connection_out(conn)


@router.delete("/{connection_id}", status_code=204)
def delete_connection(connection_id: int, project: CurrentProject, db: Db):
    db.delete(owned(db, Connection, connection_id, project, "Connection"))
    db.commit()


@router.post("/{connection_id}/test")
def test_saved(connection_id: int, project: CurrentProject, db: Db):
    """Test or reconnect a saved connection and store its status."""
    conn = owned(db, Connection, connection_id, project, "Connection")
    result = database_service.test_connection(conn)
    db.commit()
    return result
