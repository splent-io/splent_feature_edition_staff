from __future__ import annotations

from splent_io.splent_feature_edition_staff.models import EditionStaff
from splent_framework.repositories.BaseRepository import BaseRepository


class EditionStaffRepository(BaseRepository):
    def __init__(self):
        super().__init__(EditionStaff)

    def get(self, user_id: int, edition_id: int) -> EditionStaff | None:
        return EditionStaff.query.filter_by(
            user_id=user_id, edition_id=edition_id
        ).first()

    def for_user(self, user_id: int) -> list[EditionStaff]:
        return EditionStaff.query.filter_by(user_id=user_id).all()

    def for_edition(self, edition_id: int) -> list[EditionStaff]:
        return (
            EditionStaff.query.filter_by(edition_id=edition_id)
            .order_by(EditionStaff.role.asc(), EditionStaff.id.asc())
            .all()
        )
