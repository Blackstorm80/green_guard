"""Priorités canicule : sensibilité d'usage des espaces verts.

- espaces_verts.sensibilite : public sensible à la chaleur qui fréquente l'espace (aucune, ecole, creche, ehpad,
  hopital, autre ; défaut aucune), saisi à la main.

Données existantes : tous les espaces reçoivent « aucune » (valeur par défaut) ; aucune sensibilité n'est
devinée à partir du nom ou du type de l'espace. Le retour arrière supprime la colonne (les autres données des
espaces sont conservées).

Aucune nouvelle table : la Row Level Security de espaces_verts (migration 0002) couvre la colonne.

Revision ID: 0008_canicule_sensibilite
Revises: 0007_plantations
Create Date: 2026-10-07
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_canicule_sensibilite"
down_revision: Union[str, None] = "0007_plantations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SENSIBILITES = "sensibilite IN ('aucune', 'ecole', 'creche', 'ehpad', 'hopital', 'autre')"


def upgrade() -> None:
    with op.batch_alter_table("espaces_verts") as batch:
        batch.add_column(sa.Column("sensibilite", sa.String(length=20), server_default="aucune", nullable=False))
        batch.create_check_constraint(op.f("ck_espaces_verts_sensibilite"), SENSIBILITES)


def downgrade() -> None:
    with op.batch_alter_table("espaces_verts") as batch:
        batch.drop_constraint(op.f("ck_espaces_verts_sensibilite"), type_="check")
        batch.drop_column("sensibilite")
