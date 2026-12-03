"""documents: nullable path

Revision ID: 0203_documents_path_null
Revises: 0188_mission_status_from_checkin
Create Date: 2026-12-03 16:03:01.371850

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0203_documents_path_null'
down_revision: Union[str, Sequence[str], None] = '0188_mission_status_from_checkin'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("verification_document", "document_path", nullable=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column("verification_document", "document_path", nullable=False)
