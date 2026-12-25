from sqlalchemy import update
from sqlalchemy.orm import Session

from app.ai.model_registry import get_provider
from app.core.errors import AppError
from app.database.models import ModelConfig, utcnow


def check_health(model: ModelConfig) -> dict:
    """Make a real call to the model and record the outcome."""
    model.last_checked_at = utcnow()
    try:
        model.health_message = get_provider(model).health()
        model.health = "healthy"
    except AppError as exc:
        model.health, model.health_message = "failed", exc.message
    return {"ok": model.health == "healthy", "message": model.health_message}


def activate(session: Session, model: ModelConfig) -> None:
    """One active model per project."""
    session.execute(update(ModelConfig).where(ModelConfig.project_id == model.project_id).values(is_active=False))
    model.is_active = True
    session.commit()
