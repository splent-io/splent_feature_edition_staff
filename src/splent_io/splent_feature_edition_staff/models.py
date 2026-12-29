from splent_framework.dates import utcnow
from splent_framework.db import db


class EditionStaff(db.Model):
    """A user's editorial role ON a single edition.

    WordPress has one role per user for the whole site; here the role is
    scoped to an edition, so the person who runs the 2018 edition cannot
    touch the 2026 one. The site administrator (``User.role == 'admin'``) is
    the WordPress Administrator and needs no row here: they manage every
    edition.

    Roles (WordPress names, per edition):

    - ``editor``      manages ALL of the edition's content and the edition
                      itself, and assigns its staff.
    - ``author``      creates and publishes their OWN events; edits and
                      deletes only their own.
    - ``contributor`` writes their OWN events but cannot publish them (they
                      stay drafts) and cannot delete.
    """

    __tablename__ = "edition_staff"
    __table_args__ = (
        db.UniqueConstraint(
            "user_id", "edition_id", name="uq_edition_staff_user_edition"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    edition_id = db.Column(
        db.Integer,
        db.ForeignKey("edition.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role = db.Column(db.String(32), nullable=False, default="author")
    created_at = db.Column(db.DateTime, default=utcnow)

    def __repr__(self):
        return f"EditionStaff<u{self.user_id} e{self.edition_id} {self.role}>"


class EventOwnerMixin:
    """The author of an event, layered onto ``Event`` via ``refine_model``.

    Nullable and ON DELETE SET NULL: an event without an author (seeded or
    imported) is still valid, and removing the user keeps the event. Set
    automatically to the acting user on insert (see signals.py), which is how
    the author/contributor "own events" rule works without the events feature
    knowing about staff.
    """

    created_by = db.Column(
        db.Integer,
        db.ForeignKey("user.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
