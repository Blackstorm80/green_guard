"""Import du patrimoine : adresse postale et confiance du géocodage des espaces verts.

- espaces_verts.adresse (200 caractères) et espaces_verts.code_postal (10), facultatifs ;
- espaces_verts.geocodage_score (0 à 1, contrainte de bornes) : confiance de la position trouvée par géocodage ;
  NULL pour une position saisie à la main ou lue dans le fichier importé.

Données existantes : aucune adresse connue, toutes les positions sont des saisies (score NULL). Le retour arrière
supprime les trois colonnes (adresses importées perdues, positions conservées).

Revision ID: f02_import_patrimoine
Revises: fm01_fusion_back_front
Create Date: 2026-12-07
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f02_import_patrimoine"
down_revision: Union[str, None] = "fm01_fusion_back_front"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("espaces_verts") as batch:
        batch.add_column(sa.Column("adresse", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("code_postal", sa.String(length=10), nullable=True))
        batch.add_column(sa.Column("geocodage_score", sa.Float(), nullable=True))
        batch.create_check_constraint(
            op.f("ck_espaces_verts_geocodage_score"),
            "geocodage_score IS NULL OR (geocodage_score >= 0 AND geocodage_score <= 1)",
        )


def downgrade() -> None:
    with op.batch_alter_table("espaces_verts") as batch:
        batch.drop_constraint(op.f("ck_espaces_verts_geocodage_score"), type_="check")
        batch.drop_column("geocodage_score")
        batch.drop_column("code_postal")
        batch.drop_column("adresse")
