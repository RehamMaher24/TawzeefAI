import re
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool, text
from sqlalchemy.engine import Connection

import app.models  # noqa: F401 - register all mapped tables
from alembic import context
from app.core.config import get_settings
from app.core.database import Base

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
configured_url = config.get_main_option("sqlalchemy.url")
default_url = "sqlite:///./tawzeefai-dev.db"
# Preserve an explicit URL supplied by Alembic or a test runner.  This is
# especially important for PostgreSQL URLs containing test schema search_path.
if not configured_url or configured_url == default_url:
    config.set_main_option("sqlalchemy.url", get_settings().database_url)
target_metadata = Base.metadata


def _search_path(connection: Connection) -> str | None:
    url = connection.engine.url
    options = url.query.get("options")
    if options:
        match = re.search(r"(?:^|\s)-c(?:search_path|csearch_path)=([^\s]+)", str(options))
        if match:
            return match.group(1)
        match = re.search(r"(?:^|[,\s])search_path=([^,\s]+)", str(options))
        if match:
            return match.group(1)
    return None


def _configure_context(connection: Connection | None = None, **kwargs):
    configure_kwargs = dict(kwargs)
    configure_kwargs.update(
        target_metadata=target_metadata,
        compare_type=True,
    )
    if connection is not None:
        search_path = _search_path(connection)
        if search_path:
            parts = [part.strip() for part in search_path.split(",") if part.strip()]
            if parts:
                quoted = ", ".join('"' + part.replace('"', '""') + '"' for part in parts)
                connection.execute(text(f"SET search_path TO {quoted}"))
                schema = parts[0]
                configure_kwargs["include_schemas"] = True
                configure_kwargs["version_table_schema"] = schema
        configure_kwargs["connection"] = connection
    return configure_kwargs


def run_migrations_offline():
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        literal_binds=True,
        **_configure_context(),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = context.config.attributes.get("connection")
    if connectable is not None:
        context.configure(**_configure_context(connectable))
        with context.begin_transaction():
            context.run_migrations()
        return

    connectable = engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(**_configure_context(connection))
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
