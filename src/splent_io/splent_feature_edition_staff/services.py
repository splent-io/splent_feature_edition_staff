from __future__ import annotations

from splent_framework.db import db
from splent_framework.services.BaseService import BaseService

from splent_io.splent_feature_edition_staff.models import EditionStaff
from splent_io.splent_feature_edition_staff.repositories import EditionStaffRepository

# WordPress-style roles, most privileged first. "administrator" is the site
# admin (User.role == "admin"); it is never stored per edition.
ROLES = ("editor", "author", "contributor")
ROLE_LABELS = {
    "editor": "Editor",
    "author": "Author",
    "contributor": "Contributor",
}


class EditionStaffService(BaseService):
    def __init__(self):
        super().__init__(EditionStaffRepository())

    # ── Roles ───────────────────────────────────────────────────────────
    @staticmethod
    def is_admin(user) -> bool:
        return bool(
            user
            and getattr(user, "is_authenticated", False)
            and getattr(user, "role", "") == "admin"
        )

    @staticmethod
    def is_active_account(user) -> bool:
        """Whether *user* is signed in and its account is active, read as the
        framework's has_role reads it: an account without an ``active`` flag
        counts as inactive. A deactivated account whose session is still live
        must not manage staff."""
        return bool(
            user
            and getattr(user, "is_authenticated", False)
            and getattr(user, "active", False)
        )

    def role_of(self, user, edition_id) -> str | None:
        if (
            user is None
            or not getattr(user, "is_authenticated", False)
            or not edition_id
        ):
            return None
        row = self.repository.get(user.id, int(edition_id))
        return row.role if row else None

    def editions_for(self, user) -> list[int]:
        """Edition ids the user has any role on (empty for a global admin,
        who is not tied to specific editions)."""
        if user is None or not getattr(user, "is_authenticated", False):
            return []
        return [s.edition_id for s in self.repository.for_user(user.id)]

    def is_staff_anywhere(self, user) -> bool:
        return self.is_admin(user) or bool(self.editions_for(user))

    def editor_editions(self, user) -> list[int]:
        """Edition ids the user is an EDITOR of (staff management is
        editor-only). Empty for a global admin, who manages every edition."""
        if user is None or not getattr(user, "is_authenticated", False):
            return []
        return [
            s.edition_id
            for s in self.repository.for_user(user.id)
            if s.role == "editor"
        ]

    def manages_staff_anywhere(self, user) -> bool:
        """Whether the staff manager should be offered at all: active
        administrators and active editors of some edition."""
        if not self.is_active_account(user):
            return False
        return self.is_admin(user) or bool(self.editor_editions(user))

    # ── Capabilities ────────────────────────────────────────────────────
    def can(self, user, action: str, edition_id=None, obj=None) -> bool:
        """Whether *user* may perform *action* (optionally on *obj*) within
        *edition_id*. The single source of truth consulted by the enforcer."""
        if self.is_admin(user):
            return True
        role = self.role_of(user, edition_id)
        if role is None:
            return False
        owns = obj is not None and getattr(obj, "created_by", None) == getattr(
            user, "id", None
        )
        if action == "view_admin":
            return True
        if action == "create_event":
            return role in ROLES
        if action == "edit_event":
            return role == "editor" or owns
        if action == "publish_event":
            return role == "editor" or (role == "author" and owns)
        if action == "delete_event":
            return role == "editor" or (role == "author" and owns)
        if action in ("manage_edition", "manage_staff", "adopt_events"):
            return role == "editor"
        # Creating, deleting or flagging-current an edition is site-level.
        return False

    def forces_draft(self, user, edition_id) -> bool:
        """A contributor's events can never be published."""
        if self.is_admin(user):
            return False
        return self.role_of(user, edition_id) == "contributor"

    # ── Staff management ────────────────────────────────────────────────
    def list_for_edition(self, edition_id):
        return self.repository.for_edition(edition_id)

    def assign(self, user_id: int, edition_id: int, role: str) -> EditionStaff:
        role = role if role in ROLES else "author"
        row = self.repository.get(user_id, edition_id)
        if row is None:
            row = EditionStaff(user_id=user_id, edition_id=edition_id, role=role)
            db.session.add(row)
        else:
            row.role = role
        db.session.commit()
        return row

    def revoke(self, user_id: int, edition_id: int) -> None:
        row = self.repository.get(user_id, edition_id)
        if row is not None:
            db.session.delete(row)
            db.session.commit()
