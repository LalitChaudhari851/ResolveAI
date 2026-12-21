from alembic import context
from sqlalchemy import inspect

from src.database.engine import get_engine
from src.database.models import Base, Money, UTCDateTime


def render(kind, obj, autogen_context):
    if kind == "type" and isinstance(obj, Money):
        return 'sa.Numeric(14, 2).with_variant(sa.BigInteger(), "sqlite")'
    if kind == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def migrate(connection):
    tables = set(inspect(connection).get_table_names())
    if "alembic_version" not in tables and tables.intersection(Base.metadata.tables.keys()):
        raise RuntimeError("Existing unmanaged tables detected. Use a fresh ResolveAI database.")
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
        render_item=render,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


external = context.config.attributes.get("connection")
if external is not None:
    migrate(external)
else:
    engine = get_engine()
    try:
        with engine.begin() as connection:
            migrate(connection)
    finally:
        engine.dispose()
