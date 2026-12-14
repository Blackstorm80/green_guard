"""Fusion des branches de migrations : lot back (0009_exploitation) et lot front (f01_alertes_point_du_matin),
toutes deux parties de 0007_plantations.

Aucune modification du schéma : les deux branches touchent des colonnes et tables distinctes (archivage,
source des mesures, signal de vie du worker d'un côté ; alertes actionnables et point du matin de l'autre) et
s'appliquent dans n'importe quel ordre. Le retour arrière ramène simplement aux deux têtes.

Revision ID: fm01_fusion_back_front
Revises: 0009_exploitation, f01_alertes_point_du_matin
Create Date: 2026-12-06
"""
from typing import Sequence, Union

revision: str = "fm01_fusion_back_front"
down_revision: Union[str, Sequence[str], None] = ("0009_exploitation", "f01_alertes_point_du_matin")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
