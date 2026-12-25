from alembic import context

from app.database.models import Base
from app.database.session import engine


def render_item(type_, obj, autogen_context):
    """Write the custom UTC type as a plain DateTime so migrations do not import app code."""
    if type_ == "type" and type(obj).__name__ == "UTCDateTime":
        return "sa.DateTime()"
    return False


with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True,
                      render_item=render_item)
    with context.begin_transaction():
        context.run_migrations()
