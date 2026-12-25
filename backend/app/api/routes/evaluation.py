from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentProject, Db, active_prompt, owned
from app.api.schemas import EvaluationDetail, EvaluationIn, EvaluationOut
from app.core.errors import AppError
from app.database.models import Connection, Dataset, EvaluationRun, ModelConfig
from app.services import evaluation_service, prompt_service
from app.services.schema_service import require_schema

router = APIRouter(prefix="/projects/{project_id}/evaluations", tags=["Evaluation"])


@router.get("", response_model=list[EvaluationOut])
def list_runs(project: CurrentProject, db: Db):
    return db.scalars(select(EvaluationRun).where(EvaluationRun.project_id == project.id)
                      .order_by(EvaluationRun.id.desc())).all()


@router.post("", response_model=EvaluationOut, status_code=201)
def start(body: EvaluationIn, project: CurrentProject, db: Db):
    """Compare models in the background. with_execution also runs both queries, read-only."""
    conn = owned(db, Connection, body.connection_id, project, "Connection")
    require_schema(conn)
    dataset = owned(db, Dataset, body.dataset_id, project, "Dataset")
    if dataset.db_type != conn.db_type:
        raise AppError(f"This dataset is for {dataset.db_type}, but the connection is {conn.db_type}.", 422)
    model_ids = list(dict.fromkeys(body.model_ids))
    for model_id in model_ids:
        owned(db, ModelConfig, model_id, project, "Model")
    prompt = active_prompt(db, conn.id)
    content = prompt_service.get_version(db, prompt).content if prompt else prompt_service.STARTER_CONTENT
    run = EvaluationRun(project_id=project.id, connection_id=conn.id, dataset_id=dataset.id, name=body.name,
                        split=body.split, with_execution=body.with_execution, status="queued", done=0)
    evaluation_service.start(db, run, model_ids, content, body.limit)
    return run


@router.get("/{run_id}", response_model=EvaluationDetail)
def get_run(run_id: int, project: CurrentProject, db: Db):
    return owned(db, EvaluationRun, run_id, project, "Evaluation")


@router.post("/{run_id}/cancel")
def cancel(run_id: int, project: CurrentProject, db: Db):
    owned(db, EvaluationRun, run_id, project, "Evaluation")
    if not evaluation_service.cancel(run_id):
        raise AppError("This evaluation is not active.", 409)
    return {"ok": True}


@router.delete("/{run_id}", status_code=204)
def delete(run_id: int, project: CurrentProject, db: Db):
    run = owned(db, EvaluationRun, run_id, project, "Evaluation")
    if run.status in ("queued", "running"):
        raise AppError("Stop this evaluation before deleting it.", 409)
    db.delete(run)
    db.commit()
