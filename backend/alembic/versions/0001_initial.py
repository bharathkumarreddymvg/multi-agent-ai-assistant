"""initial schema (created from models) + pgvector + FTS index

Revision ID: 0001
"""
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

from alembic import op
from app.database.session import Base
import app.database.models  # noqa: F401


def upgrade():
    bind = op.get_bind()
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind=bind)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chunks_fts ON document_chunks "
        "USING gin (to_tsvector('english', content))"
    )


def downgrade():
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
