"""Edition-scoped access control for the events and editions admin.

Two pieces work together, and neither events nor editions knows about them.
Both read STAFF_ENDPOINTS, the screens the staff of an edition may open, so
they cannot drift apart.

The enforcer is a ``before_request`` hook: it reads the request's endpoint and
arguments, works out which edition and object are in scope, and aborts with
403 when the current user's role in that edition does not allow the action.
It runs before the view, so it narrows whatever the view's own gate allows.
It refuses by default: a screen under events.admin or editions.admin that is
not in STAFF_ENDPOINTS, such as one a later version of events adds, stays
closed to the staff of an edition until it is added there with its check.

The access policy (``staff_of_some_edition``) answers for the view's own gate.
The events and editions admin ask for a panel role, and the staff of an
edition have the plain account role "user", so without the policy those
screens would refuse them before the enforcer's per-edition rules mattered.
For the screens in STAFF_ENDPOINTS it lets in an account that holds a role in
some edition and refuses one that holds none, so a panel account with the
"staff" role but no edition does not see a link the enforcer would answer
with 403. For every other screen, and for the site administrator, it passes
and the roles decide. Versions of events and editions that only ask for a
login never consult the policy, and the enforcer alone keeps them narrowed.

The enforcer also refuses a deactivated account whose session is still live,
the site administrator's included, as role_required does, so a version of
events or editions that only asks for a login is covered too.

The site administrator (User.role == 'admin') passes every check. A user with
no edition role is refused the events/editions admin entirely.
"""

from __future__ import annotations

from types import MappingProxyType

from flask import abort, request
from flask_login import current_user

from splent_framework.services.service_locator import service_proxy

# The admin screens of events and editions, as endpoint prefixes. The enforcer
# narrows these and the access policy is registered for each of them.
ADMIN_PREFIXES = ("events.admin", "editions.admin")

# Creating, deleting or flagging an edition as current is site-level: only the
# administrator does it. Editors manage the editions they already run. These
# are left out of STAFF_ENDPOINTS on purpose, so the enforcer refuses them.
ADMIN_ONLY_ENDPOINTS = frozenset(
    {
        "editions.admin_new",
        "editions.admin_delete",
        "editions.admin_set_current",
    }
)


def _svc():
    return service_proxy("EditionStaffService")


def _event(event_id):
    try:
        from splent_io.splent_feature_events.models import Event

        return Event.query.get(int(event_id))
    except Exception:
        return None


# ── Checks, one per kind of screen ──────────────────────────────────────
# Each takes the service and the request's view arguments and answers whether
# the current user, already known to hold a role in some edition, may go on.


def _any_edition_role(svc, args):
    # The lists are read-only; rows they cannot edit 403 on click.
    return True


def _new_event(svc, args):
    if request.method == "GET":
        return True  # the form lets them choose one of their editions
    edition_id = (request.form.get("edition_id") or "").strip()
    if not edition_id:  # an event outside any edition is site-level
        return False
    return svc.can(current_user, "create_event", edition_id)


def _on_the_event(action):
    def check(svc, args):
        event = _event(args.get("event_id"))
        if event is None:
            return True  # let the view 404
        return svc.can(current_user, action, event.edition_id, obj=event)

    return check


def _on_the_edition(action):
    def check(svc, args):
        return svc.can(current_user, action, args.get("edition_id"))

    return check


# The gallery, the posters and the sponsors are the edition's own page, like
# the name, dates and venue admin_edit changes, so they ask for the same
# capability: manage_edition, which only the editor of that edition has.
_manage_the_edition = _on_the_edition("manage_edition")

# Every screen the staff of an edition may open, with the check the enforcer
# runs before it. The access policy answers for exactly these endpoints. Read
# only, since a screen added here at run time would open it to every staff
# member of every edition.
STAFF_ENDPOINTS = MappingProxyType(
    {
        # Events admin
        "events.admin_index": _any_edition_role,
        "events.admin_new": _new_event,
        "events.admin_edit": _on_the_event("edit_event"),
        "events.admin_move": _on_the_event("edit_event"),
        "events.admin_delete": _on_the_event("delete_event"),
        # Editions admin
        "editions.admin_index": _any_edition_role,
        "editions.admin_edit": _manage_the_edition,
        "editions.admin_adopt": _on_the_edition("adopt_events"),
        "editions.admin_photos": _manage_the_edition,
        "editions.admin_photos_attach": _manage_the_edition,
        "editions.admin_photos_detach": _manage_the_edition,
        "editions.admin_photos_reorder": _manage_the_edition,
        "editions.admin_sponsors": _manage_the_edition,
        "editions.admin_sponsors_attach": _manage_the_edition,
        "editions.admin_sponsors_detach": _manage_the_edition,
    }
)


def staff_of_some_edition(user, endpoint, view_args):
    """Access policy for the events and editions admin.

    None for the site administrator, before any query, so the roles let them
    in even when the staff table cannot be read. For the screens in
    STAFF_ENDPOINTS, True for an account that holds a role in some edition
    and False for one that holds none. None for every other screen, so the
    roles decide there. What the account may do in each edition is the
    enforcer's business.
    """
    svc = _svc()
    if svc.is_admin(user):
        return None
    if endpoint not in STAFF_ENDPOINTS:
        return None
    return bool(svc.editions_for(user))


def enforce_edition_scope():
    """The ``before_request`` hook: 403 for what the edition role forbids."""
    endpoint = request.endpoint or ""
    if not endpoint.startswith(ADMIN_PREFIXES):
        return None
    if not current_user.is_authenticated:
        return None  # let the view's gate send them to the login page
    svc = _svc()
    # A deactivated account whose session is still live manages nothing,
    # also on a screen whose own gate only asks for a login.
    if not svc.is_active_account(current_user):
        abort(403)
    if svc.is_admin(current_user):
        return None

    # A non-admin with no edition role has no business here at all.
    if not svc.editions_for(current_user):
        abort(403)

    # Refused unless this feature has decided the screen and its check passes.
    check = STAFF_ENDPOINTS.get(endpoint)
    if check is None or not check(svc, request.view_args or {}):
        abort(403)
    return None


def install(app):
    app.before_request(enforce_edition_scope)
