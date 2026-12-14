"""Alertes actionnables et point du matin par e-mail.

- notifications.reporte_jusqu_au (facultatif) : « Reporter 24 h » masque l'alerte jusqu'à cet instant ;
- users.point_du_matin (défaut faux) : abonnement au récapitulatif quotidien par e-mail ;
- users.point_du_matin_envoye_le (facultatif) : jour du dernier envoi (jamais deux envois le même jour).

Données existantes : aucune alerte n'est reportée et personne n'est abonné (l'abonnement est un choix de
chaque utilisateur, jamais présumé). Le retour arrière supprime les trois colonnes : les notifications et les
comptes sont conservés, seuls les reports en cours et les abonnements sont perdus.

Revision ID: f01_alertes_point_du_matin
Revises: 0007_plantations
Create Date: 2026-10-07
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f01_alertes_point_du_matin"
down_revision: Union[str, None] = "0007_plantations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("notifications") as batch:
        batch.add_column(sa.Column("reporte_jusqu_au", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("point_du_matin", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("point_du_matin_envoye_le", sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("point_du_matin_envoye_le")
        batch.drop_column("point_du_matin")
    with op.batch_alter_table("notifications") as batch:
        batch.drop_column("reporte_jusqu_au")
