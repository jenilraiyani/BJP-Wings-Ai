from collections import Counter
from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentProject, Db, commit_unique
from app.api.routes.history import history_out
from app.api.schemas import ProjectIn, ProjectOut
from app.core.errors import AppError
from app.database.models import (Connection, EvaluationRun, ModelConfig, Project, QueryHistory, TrainingRun, utcnow)

router = APIRouter(prefix="/projects", tags=["Projects"])
DUPLICATE = "A project with this name already exists."


@router.get("", response_model=list[ProjectOut])
def list_projects(db: Db):
    return db.scalars(select(Project).order_by(Project.name)).all()


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectIn, db: Db):
    project = Project(**body.model_dump())
    db.add(project)
    commit_unique(db, DUPLICATE)
    return project


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project: CurrentProject):
    return project


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(body: ProjectIn, project: CurrentProject, db: Db):
    project.name, project.description = body.name, body.description
    commit_unique(db, DUPLICATE)
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(project: CurrentProject, db: Db):
    for kind in (TrainingRun, EvaluationRun):
        if db.scalar(select(kind.id).where(kind.project_id == project.id, kind.status.in_(["queued", "running"]))):
            raise AppError("Stop the running training or evaluation before deleting this project.", 409)
    db.delete(project)
    db.commit()


@router.get("/{project_id}/dashboard", tags=["Dashboard"])
def dashboard(project: CurrentProject, db: Db):
    connections = db.scalars(select(Connection).where(Connection.project_id == project.id)
                             .order_by(Connection.name)).all()
    models = db.scalars(select(ModelConfig).where(ModelConfig.project_id == project.id)
                        .order_by(ModelConfig.name)).all()
    rows = db.execute(select(QueryHistory.status, QueryHistory.created_at, QueryHistory.model_label,
                             QueryHistory.generation_ms).where(QueryHistory.project_id == project.id)).all()
    statuses = Counter(r.status for r in rows)
    answered = len(rows) - statuses["clarification"]

    today = utcnow().astimezone().date()
    days = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    per_day = Counter((r.created_at.astimezone().date(), "valid" if r.status == "valid" else "other") for r in rows)
    by_model: dict[str, list] = {}
    for row in rows:
        by_model.setdefault(row.model_label, []).append(row)
    recent = db.scalars(select(QueryHistory).where(QueryHistory.project_id == project.id)
                        .order_by(QueryHistory.id.desc()).limit(6)).all()
    return {
        "totals": {
            "connections": len(connections),
            "tables": sum(len((c.schema_data or {}).get("tables", [])) for c in connections),
            "models": len(models),
            "queries": len(rows),
            "success_rate": statuses["valid"] / answered if answered else None,
        },
        "statuses": statuses,
        "activity": [{"date": d.isoformat(), "valid": per_day[(d, "valid")], "other": per_day[(d, "other")]}
                     for d in days],
        "by_model": [{"model": label, "queries": len(items),
                      "avg_ms": round(sum(i.generation_ms for i in items) / len(items)),
                      "valid": sum(i.status == "valid" for i in items)} for label, items in by_model.items()],
        "connections": [{"id": c.id, "name": c.name, "db_type": c.db_type, "status": c.status,
                         "tables": len((c.schema_data or {}).get("tables", [])),
                         "last_checked_at": c.last_checked_at} for c in connections],
        "models": [{"id": m.id, "name": m.name, "provider": m.provider, "health": m.health,
                    "is_active": m.is_active} for m in models],
        "recent": [history_out(r) for r in recent],
    }
