"""SQLAlchemy hooks that make ownership and the contributor rule work without
the events feature knowing about staff.

On insert, an event with no author is stamped with the acting user, so the
author/contributor "own events" checks have something to compare against. On
insert and update, a contributor's event is forced to draft, so the rule
"contributors cannot publish" holds even if a form somehow submits published.

Both are no-ops outside a request (seeders, the console, the archive import),
where there is no acting user.
"""

from __future__ import annotations

from sqlalchemy import event as sa_event


def register_event_hooks():
    from splent_io.splent_feature_events.models import Event

    @sa_event.listens_for(Event, "before_insert")
    def _stamp_and_guard_insert(mapper, connection, target):
        _stamp_owner(target)
        _enforce_contributor_draft(target)

    @sa_event.listens_for(Event, "before_update")
    def _guard_update(mapper, connection, target):
        _enforce_contributor_draft(target)


def _current_user():
    try:
        from flask import has_request_context
        from flask_login import current_user

        if not has_request_context() or not current_user.is_authenticated:
            return None
        return current_user
    except Exception:
        return None


def _stamp_owner(target):
    if getattr(target, "created_by", None) is not None:
        return
    user = _current_user()
    if user is not None:
        target.created_by = user.id


def _enforce_contributor_draft(target):
    user = _current_user()
    if user is None:
        return
    try:
        from splent_framework.services.service_locator import service_proxy

        if service_proxy("EditionStaffService").forces_draft(
            user, getattr(target, "edition_id", None)
        ):
            target.published = False
    except Exception:
        pass
