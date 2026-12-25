from typing import Annotated, TypeVar

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFound
from app.database.models import ModelConfig, Project, PromptConfig
from app.database.session import get_session

Db = Annotated[Session, Depends(get_session)]
T = TypeVar("T")


def current_project(project_id: int, db: Db) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise AppError("Project not found.", 404, "not_found")
    return project


CurrentProject = Annotated[Project, Depends(current_project)]


def owned(db: Session, kind: type[T], item_id: int, project: Project, label: str) -> T:
    """Load a row only if it belongs to the project. This is what keeps projects isolated."""
    row = db.get(kind, item_id)
    if row is None or row.project_id != project.id:
        raise NotFound(label)
    return row


def commit_unique(db: Session, message: str) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(message, 409, "duplicate") from exc


def resolve_model(db: Session, project: Project, model_id: int | None) -> ModelConfig:
    if model_id is not None:
        return owned(db, ModelConfig, model_id, project, "Model")
    model = db.scalar(select(ModelConfig).where(ModelConfig.project_id == project.id, ModelConfig.is_active))
    if model is None:
        raise AppError("No model is active. Add one in Model Manager and activate it.", 409, "no_model")
    return model


def active_prompt(db: Session, connection_id: int) -> PromptConfig | None:
    return db.scalar(select(PromptConfig).where(PromptConfig.connection_id == connection_id, PromptConfig.is_active))
