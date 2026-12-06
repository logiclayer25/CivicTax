"""Persist OCR confidence per extracted field."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision="003_document_field_confidences"
down_revision="002_verification_results"
branch_labels=None
depends_on=None

def upgrade():
    columns={c["name"] for c in inspect(op.get_bind()).get_columns("uploaded_documents")}
    if "field_confidences" not in columns:
        op.add_column("uploaded_documents",sa.Column("field_confidences",sa.JSON(),nullable=False,server_default="{}"))

def downgrade():
    columns={c["name"] for c in inspect(op.get_bind()).get_columns("uploaded_documents")}
    if "field_confidences" in columns:op.drop_column("uploaded_documents","field_confidences")
