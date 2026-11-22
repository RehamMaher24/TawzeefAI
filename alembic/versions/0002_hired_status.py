"""Add the human-confirmed hired workflow state.

Revision ID: 0002_hired_status
"""

from alembic import op

revision = "0002_hired_status"
down_revision = "0001_backend_schema"
branch_labels = None
depends_on = None

_old = "status IN ('applied', 'screened', 'shortlisted', 'awaiting_candidate_response', 'interview_scheduled', 'interviewed', 'offered', 'rejected', 'withdrawn')"
_new = "status IN ('applied', 'screened', 'shortlisted', 'awaiting_candidate_response', 'interview_scheduled', 'interviewed', 'offered', 'hired', 'rejected', 'withdrawn')"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("applications", recreate="always") as batch:
            batch.drop_constraint("ck_application_status", type_="check")
            batch.create_check_constraint("ck_application_status", _new)
    else:
        op.drop_constraint("ck_application_status", "applications", type_="check")
        op.create_check_constraint("ck_application_status", "applications", _new)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("applications", recreate="always") as batch:
            batch.drop_constraint("ck_application_status", type_="check")
            batch.create_check_constraint("ck_application_status", _old)
    else:
        op.drop_constraint("ck_application_status", "applications", type_="check")
        op.create_check_constraint("ck_application_status", "applications", _old)
