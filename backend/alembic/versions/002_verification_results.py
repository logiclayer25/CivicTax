"""Persist calculation-backed document verification results."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision="002_verification_results"
down_revision="001_initial"
branch_labels=None
depends_on=None

def upgrade():
    if not inspect(op.get_bind()).has_table("verification_results"):
        op.create_table(
            "verification_results",
            sa.Column("id",sa.Integer(),primary_key=True),
            sa.Column("document_id",sa.Integer(),sa.ForeignKey("uploaded_documents.id"),nullable=False),
            sa.Column("user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
            sa.Column("category",sa.String(32),nullable=False),
            sa.Column("status",sa.String(32),nullable=False),
            sa.Column("extracted_fields",sa.JSON(),nullable=False),
            sa.Column("expected_values",sa.JSON(),nullable=False),
            sa.Column("differences",sa.JSON(),nullable=False),
            sa.Column("explanation",sa.Text(),nullable=False),
            sa.Column("created_at",sa.DateTime(),nullable=False),
        )
        op.create_index("ix_verification_results_document_id","verification_results",["document_id"])
        op.create_index("ix_verification_results_user_id","verification_results",["user_id"])

def downgrade():
    if inspect(op.get_bind()).has_table("verification_results"):
        op.drop_index("ix_verification_results_user_id",table_name="verification_results")
        op.drop_index("ix_verification_results_document_id",table_name="verification_results")
        op.drop_table("verification_results")
