"""Edition-scoped access control for the events and editions admin.

Installed as a ``before_request`` hook, so the events and editions features
need no change: this reads the request's endpoint and arguments, works out
which edition and object are in scope, and aborts with 403 when the current
user's role does not allow the action. When this feature is not installed,
nothing runs and those admins behave as before (any logged-in user).

The site administrator (User.role == 'admin') passes every check. A user with
no edition role is refused the events/editions admin entirely.
"""

from __future__ import annotations

from flask import abort, request
from flask_login import current_user

from splent_framework.services.service_locator import service_proxy

# Creating, deleting or flagging an edition as current is site-level: only the
# administrator does it. Editors manage the editions they already run.
ADMIN_ONLY_ENDPOINTS = {
    "editions.admin_new",
    "editions.admin_delete",
    "editions.admin_set_current",
}


def _svc():
    return service_proxy("EditionStaffService")


def _event(event_id):
    try:
        from splent_io.splent_feature_events.models import Event

        return Event.query.get(int(event_id))
    except Exception:
        return None


def install(app):
    @app.before_request
    def _enforce_edition_scope():
        endpoint = request.endpoint or ""
        if not (
            endpoint.startswith("events.admin") or endpoint.startswith("editions.admin")
        ):
            return None
        if not current_user.is_authenticated:
            return None  # let @login_required send them to the login page
        svc = _svc()
        if svc.is_admin(current_user):
            return None

        # A non-admin with no edition role has no business here at all.
        if not svc.editions_for(current_user):
            abort(403)

        args = request.view_args or {}

        # ── Editions admin ──────────────────────────────────────────────
        if endpoint in ADMIN_ONLY_ENDPOINTS:
            abort(403)
        if endpoint == "editions.admin_index":
            return None  # the list is read-only; rows they cannot edit 403 on click
        if endpoint == "editions.admin_edit":
            if not svc.can(current_user, "manage_edition", args.get("edition_id")):
                abort(403)
            return None
        if endpoint == "editions.admin_adopt":
            if not svc.can(current_user, "adopt_events", args.get("edition_id")):
                abort(403)
            return None

        # ── Events admin ────────────────────────────────────────────────
        if endpoint == "events.admin_index":
            return None
        if endpoint == "events.admin_new":
            if request.method == "GET":
                return None  # the form lets them choose one of their editions
            edition_id = (request.form.get("edition_id") or "").strip()
            if not edition_id:  # an event outside any edition is site-level
                abort(403)
            if not svc.can(current_user, "create_event", edition_id):
                abort(403)
            return None
        if endpoint in (
            "events.admin_edit",
            "events.admin_move",
            "events.admin_delete",
        ):
            event = _event(args.get("event_id"))
            if event is None:
                return None  # let the view 404
            action = (
                "delete_event" if endpoint == "events.admin_delete" else "edit_event"
            )
            if not svc.can(current_user, action, event.edition_id, obj=event):
                abort(403)
            return None
        return None
