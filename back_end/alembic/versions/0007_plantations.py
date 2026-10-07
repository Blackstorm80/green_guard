"""Plantations sous garantie de reprise, rattachées à un espace.

- plantations : espèce (libellé libre), nombre de végétaux, date de plantation, fin de garantie, statut
  (en_garantie, reprise, echec, remplacee ; défaut en_garantie), notes, créateur.

Données existantes : aucune plantation n'est créée. La date de plantation déjà saisie sur un espace
(migration 0006) est conservée telle quelle et reste prioritaire pour la dérogation sécheresse ; en créer une
plantation inventerait une espèce et un nombre de végétaux. Le retour arrière supprime la table (les espaces
et leur date de plantation sont conservés).

PostgreSQL : la table est soumise à la même Row Level Security que les autres tables rattachées à un espace
(migration 0002).

Revision ID: 0007_plantations
Revises: 0006_mode_secheresse
Create Date: 2026-10-05
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_plantations"
down_revision: Union[str, None] = "0006_mode_secheresse"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

STATUTS = "statut IN ('en_garantie', 'reprise', 'echec', 'remplacee')"
POLITIQUE = "isolation_organisation"
CONDITION_RLS = (
    "(EXISTS (SELECT 1 FROM espaces_verts e WHERE e.id = plantations.espace_id)) "
    "OR current_setting('app.contourner_rls', true) = 'on'"
)


def upgrade() -> None:
    op.create_table(
        "plantations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("espace_id", sa.Integer(), nullable=False),
        sa.Column("espece_libelle", sa.String(length=200), nullable=False),
        sa.Column("nombre", sa.Integer(), server_default="1", nullable=False),
        sa.Column("date_plantation", sa.Date(), nullable=False),
        sa.Column("fin_garantie", sa.Date(), nullable=False),
        sa.Column("statut", sa.String(length=20), server_default="en_garantie", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cree_le", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("cree_par", sa.Integer(), nullable=True),
        sa.CheckConstraint(STATUTS, name=op.f("ck_plantations_statut")),
        sa.CheckConstraint("nombre > 0", name=op.f("ck_plantations_nombre_positif")),
        sa.CheckConstraint("fin_garantie >= date_plantation", name=op.f("ck_plantations_fin_garantie")),
        sa.ForeignKeyConstraint(["espace_id"], ["espaces_verts.id"],
                                name=op.f("fk_plantations_espace_id_espaces_verts"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cree_par"], ["users.id"], name=op.f("fk_plantations_cree_par_users"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plantations")),
    )
    op.create_index(op.f("ix_plantations_id"), "plantations", ["id"], unique=False)
    op.create_index(op.f("ix_plantations_espace_id"), "plantations", ["espace_id"], unique=False)

    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE plantations ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE plantations FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {POLITIQUE} ON plantations USING ({CONDITION_RLS}) WITH CHECK ({CONDITION_RLS})")


def downgrade() -> None:
    # La politique RLS disparaît avec la table
    op.drop_index(op.f("ix_plantations_espace_id"), table_name="plantations")
    op.drop_index(op.f("ix_plantations_id"), table_name="plantations")
    op.drop_table("plantations")
