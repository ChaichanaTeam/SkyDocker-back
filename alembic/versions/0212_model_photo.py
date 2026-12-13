"""model: photo in the public catalog bucket

Revision ID: 0212_model_photo
Revises: 0209_country_activity_coverage
Create Date: 2026-12-13 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0212_model_photo'
down_revision: Union[str, Sequence[str], None] = '0209_country_activity_coverage'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Key in the catalog bucket without the bucket name, NULL while the model has no photo
    op.add_column("model", sa.Column("photo_path", sa.VARCHAR(255), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("model", "photo_path")
