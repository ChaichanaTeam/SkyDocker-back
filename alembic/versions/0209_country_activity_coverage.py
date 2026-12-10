"""country: activity coverage

Revision ID: 0209_country_activity_coverage
Revises: 0203_documents_path_null
Create Date: 2026-12-07 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0209_country_activity_coverage'
down_revision: Union[str, Sequence[str], None] = '0203_documents_path_null'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("country", sa.Column("activity_synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("country", sa.Column("activity_covered_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("country", "activity_covered_until")
    op.drop_column("country", "activity_synced_at")
