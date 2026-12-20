"""
ContractLens — Alembic env.py
Configured to use our SQLAlchemy models for autogenerate.
"""

from logging.config import fileConfig
from sqlalchemy import engine_from_config, pool
from alembic import context
import sys
import os

# Add the backend/app path so models can be imported
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.database import Base
from app.core.config import settings

# Import all models so Alembic can detect them
import app.users.organization  # noqa: F401
import app.users.user  # noqa: F401
import app.contracts.contract  # noqa: F401
import app.contracts.contract_clause  # noqa: F401
import app.decisions.decision  # noqa: F401
import app.actions.action  # noqa: F401
import app.actions.outcome  # noqa: F401
import app.intelligence.agent_run  # noqa: F401
import app.mcp_integration.mcp_connection  # noqa: F401
import app.reports.audit_log  # noqa: F401
import app.core.org_settings  # noqa: F401
import app.integrations.webhook  # noqa: F401

config = context.config

# Override sqlalchemy.url from our settings
config.set_main_option("sqlalchemy.url", settings.database_url)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
