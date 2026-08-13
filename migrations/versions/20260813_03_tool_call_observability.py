import sqlalchemy as sa
from alembic import op

revision = "20260813_03"
down_revision = "20260813_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tool_calls", sa.Column("request_id", sa.String(length=64), nullable=True))
    op.add_column(
        "tool_calls",
        sa.Column("failure_classification", sa.String(length=16), nullable=True),
    )
    op.create_index("ix_tool_calls_request_id", "tool_calls", ["request_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_tool_calls_request_id", table_name="tool_calls")
    op.drop_column("tool_calls", "failure_classification")
    op.drop_column("tool_calls", "request_id")
