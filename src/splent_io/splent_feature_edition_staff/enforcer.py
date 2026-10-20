"""Edition-scoped access control for the events and editions admin.

Two pieces work together, and neither events nor editions knows about them.

The enforcer is a ``before_request`` hook: it reads the request's endpoint and
arguments, works out which edition and object are in scope, and aborts with
403 when the current user's role in that edition does not allow the action.
It runs before the view, so it narrows whatever the view's own gate allows.

The access policy (``staff_of_some_edition``) answers for the view's own gate.
The events and editions admin ask for a panel role, and the staff of an
edition have the plain account role "user", so without the policy those
screens would refuse them before the enforcer's per-edition rules mattered.
The policy lets in an account that holds a role in some edition and leaves
everyone else to the roles; the enforcer has already refused what that
account may not do in the edition at hand. Versions of events and editions
that only ask for a login never consult the policy, and the enforcer alone
keeps them narrowed as before.

The site administrator (User.role == 'admin') passes every check. A user with
no edition role is refused the events/editions admin entirely.
"""

from __future__ import annotations

from flask import abort, request
from flask_login import current_user

from splent_framework.services.service_locator import service_proxy

# The admin screens of events and editions, as endpoint prefixes. The enforcer
# narrows these and the access policy is registered for each of them.
ADMIN_PREFIXES = ("events.admin", "editions.admin")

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


def staff_of_some_edition(user, endpoint, view_args):
    """Access policy for the events and editions admin.

    True for an account that holds a role in some edition, so its plain
    account role does not keep it out; None for everyone else, so the site
    administrator and the panel roles are decided by the roles as before.
    What the account may do in each edition is the enforcer's business.
    """
    return True if _svc().editions_for(user) else None


def install(app):
    @app.before_request
    def _enforce_edition_scope():
        endpoint = request.endpoint or ""
        if not endpoint.startswith(ADMIN_PREFIXES):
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
