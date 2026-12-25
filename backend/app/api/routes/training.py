import shutil

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentProject, Db, owned
from app.api.routes.models import model_out
from app.api.schemas import ModelOut, TrainingIn, TrainingOut
from app.core.config import get_settings
from app.core.errors import AppError
from app.database.models import Dataset, ModelConfig, TrainingRun
from app.services import training_service

router = APIRouter(prefix="/projects/{project_id}/training", tags=["Training"])


@router.get("/readiness/{dataset_id}")
def readiness(dataset_id: int, project: CurrentProject, db: Db):
    return training_service.readiness(db, owned(db, Dataset, dataset_id, project, "Dataset"))


@router.get("", response_model=list[TrainingOut])
def list_runs(project: CurrentProject, db: Db):
    return db.scalars(select(TrainingRun).where(TrainingRun.project_id == project.id)
                      .order_by(TrainingRun.id.desc())).all()


@router.post("", response_model=TrainingOut, status_code=201)
def start(body: TrainingIn, project: CurrentProject, db: Db):
    """Start real training in the background. Refused when there is not enough data."""
    owned(db, Dataset, body.dataset_id, project, "Dataset")
    run = TrainingRun(project_id=project.id, dataset_id=body.dataset_id, name=body.name, status="queued",
                      architecture=body.architecture, params=body.params.model_dump())
    training_service.start(db, run)
    return run


@router.post("/{run_id}/cancel")
def cancel(run_id: int, project: CurrentProject, db: Db):
    owned(db, TrainingRun, run_id, project, "Training run")
    if not training_service.cancel(run_id):
        raise AppError("This run is not active.", 409)
    return {"ok": True}


@router.post("/{run_id}/register", response_model=ModelOut)
def register(run_id: int, project: CurrentProject, db: Db):
    """Add a completed run's best checkpoint to Model Manager."""
    run = owned(db, TrainingRun, run_id, project, "Training run")
    if run.status != "completed":
        raise AppError("Only a completed run can be used as a model.", 409)
    if run.model_id:
        raise AppError("This run is already in Model Manager.", 409)
    model = ModelConfig(project_id=project.id, name=run.name, provider="custom_pytorch", model_name=run.checkpoint,
                        max_output_tokens=512, context_length=4096, settings={"device": run.params["device"]})
    db.add(model)
    db.flush()
    run.model_id = model.id
    db.commit()
    return model_out(model)


@router.delete("/{run_id}", status_code=204)
def delete(run_id: int, project: CurrentProject, db: Db):
    run = owned(db, TrainingRun, run_id, project, "Training run")
    if run.status in ("queued", "running"):
        raise AppError("Stop this run before deleting it.", 409)
    if run.model_id:
        raise AppError("A model uses this checkpoint. Delete that model first.", 409)
    db.delete(run)
    db.commit()
    shutil.rmtree(get_settings().checkpoints_dir / f"run-{run_id}", ignore_errors=True)
