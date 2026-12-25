import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, or_, select

from app.api.deps import CurrentProject, Db, owned
from app.api.schemas import HistoryOut, HistoryPage, HistoryPatch
from app.database.models import QueryHistory

router = APIRouter(prefix="/projects/{project_id}/history", tags=["History"])


def history_out(row: QueryHistory) -> HistoryOut:
    return HistoryOut.model_validate(row)


def _filtered(project, search, status, connection_id, model_id, saved, since, until):
    query = select(QueryHistory).where(QueryHistory.project_id == project.id)
    if search:
        query = query.where(or_(QueryHistory.question.icontains(search, autoescape=True),
                                QueryHistory.sql.icontains(search, autoescape=True)))
    if status:
        query = query.where(QueryHistory.status == status)
    if connection_id:
        query = query.where(QueryHistory.connection_id == connection_id)
    if model_id:
        query = query.where(QueryHistory.model_id == model_id)
    if saved is not None:
        query = query.where(QueryHistory.saved == saved)
    if since:
        query = query.where(QueryHistory.created_at >= datetime.combine(since, time()).astimezone())
    if until:
        query = query.where(QueryHistory.created_at < datetime.combine(until + timedelta(days=1), time()).astimezone())
    return query


Status = Literal["valid", "invalid", "clarification", "error"]


@router.get("", response_model=HistoryPage)
def list_history(project: CurrentProject, db: Db, search: str = "", status: Status | None = None,
                 connection_id: int | None = None, model_id: int | None = None, saved: bool | None = None,
                 since: date | None = None, until: date | None = None,
                 limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0)):
    query = _filtered(project, search, status, connection_id, model_id, saved, since, until)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(QueryHistory.id.desc()).limit(limit).offset(offset))
    return HistoryPage(items=[history_out(r) for r in rows], total=total)


def _csv_safe(value) -> str:
    """Stop spreadsheet apps from treating exported text as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t")) else text


@router.get("/export")
def export(project: CurrentProject, db: Db, format: Literal["csv", "json"] = "csv", search: str = "",
           status: Status | None = None, connection_id: int | None = None, model_id: int | None = None,
           saved: bool | None = None, since: date | None = None, until: date | None = None):
    rows = [history_out(r) for r in db.scalars(
        _filtered(project, search, status, connection_id, model_id, saved, since, until)
        .order_by(QueryHistory.id.desc()))]
    if format == "json":
        return [r.model_dump(mode="json") for r in rows]
    fields = ["created_at", "question", "sql", "status", "connection_name", "db_type", "model_label", "prompt_name",
              "prompt_version", "generation_ms", "explanation", "clarification", "error"]
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(fields)
    writer.writerows([[_csv_safe(getattr(r, f)) for f in fields] for r in rows])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=query-history.csv"})


@router.get("/{history_id}", response_model=HistoryOut)
def get_entry(history_id: int, project: CurrentProject, db: Db):
    return history_out(owned(db, QueryHistory, history_id, project, "Query"))


@router.patch("/{history_id}", response_model=HistoryOut)
def update_entry(history_id: int, body: HistoryPatch, project: CurrentProject, db: Db):
    row = owned(db, QueryHistory, history_id, project, "Query")
    row.saved = body.saved
    db.commit()
    return history_out(row)


@router.delete("/{history_id}", status_code=204)
def delete_entry(history_id: int, project: CurrentProject, db: Db):
    db.delete(owned(db, QueryHistory, history_id, project, "Query"))
    db.commit()
