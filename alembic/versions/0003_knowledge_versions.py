"""Enforce one active knowledge version and unique version numbers per document stream."""

from alembic import op

revision = "0003_knowledge_versions"
down_revision = "0002_hired_status"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE UNIQUE INDEX uq_knowledge_stream_version ON knowledge_documents (title, doc_type, COALESCE(job_id, ''), version)")
    op.execute("CREATE UNIQUE INDEX uq_knowledge_active_stream ON knowledge_documents (title, doc_type, COALESCE(job_id, '')) WHERE active = true")


def downgrade():
    op.execute("DROP INDEX uq_knowledge_active_stream")
    op.execute("DROP INDEX uq_knowledge_stream_version")
