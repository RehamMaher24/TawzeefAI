"""Add an optional full name to user accounts."""

import sqlalchemy as sa

from alembic import op

revision = "0004_user_full_name"
down_revision = "0003_knowledge_versions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("full_name", sa.String(length=255), nullable=True))


def downgrade():
    op.drop_column("users", "full_name")
