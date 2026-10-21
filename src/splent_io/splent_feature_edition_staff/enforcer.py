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
with 403. On a screen whose check reads nothing but the edition, asked with
view_args that name one, it runs that check instead, so the button of each
row of the editions list follows what its screen allows in that edition. On
a screen whose check reads the event, asked with view_args that name one, it
runs the check the enforcer runs there, so the buttons of each row of the
events list follow what their screens allow for that event.
Every other screen under ADMIN_PREFIXES it refuses to all but the
site administrator, as the enforcer does, so a control that asks for one of
them, such as the current edition flag of the editions form, is offered to
the site administrator only. For the site administrator it passes and the
roles decide. Versions of events and editions that only ask for a login
never consult the policy, and the enforcer alone keeps them narrowed.

The enforcer also refuses a deactivated account whose session is still live,
the site administrator's included, as role_required does, so a version of
events or editions that only asks for a login is covered too.

The events admin saves every column its form sends, the event's edition and
its author included. Moving an event to another edition asks for what adding
one there asks for, and taking it out of every edition is site-level, as
adding one outside any edition is. Naming the author is site-level too, so a
form that names anyone but the event's author, or for a new event anyone but
the account adding it, is refused. That is decided here and not at flush time
in signals.py, because a flush cannot tell the form from code that names an
author on purpose, and a refusal leaves the whole save undone, as a refused
move does. The edition selector of that form offers only the editions the
account may add events to (``event_editions_for``, which signals.py hands to
the editions feature), so the form itself offers no move it refuses.

The editions admin saves the current edition flag its form sends. Saying
which edition is current is site-level, as admin_set_current is, so a save
whose flag differs from the edition's own is refused to all but the site
administrator. The site also shows another edition as current when the
flagged one is unpublished, or, with none flagged, when the published
edition that starts last changes, the one with the higher number when two
start on the same day. So the editor of an edition may not unpublish the
flagged one, and a save that changes whether the edition is published, its
start date or its number is refused when it would change the edition the
editions feature calls current. These are SAVE_RULES. The editor may open
the form and only the save is refused, so it goes back to the form with the
reason flashed rather than to a bare 403.

An edition id that is not all digits, from the form or the URL, is refused
like one the account holds no role in.

The site administrator (User.role == 'admin') passes every check. A user with
no edition role is refused the events/editions admin entirely.
"""

from __future__ import annotations

from types import MappingProxyType

from flask import abort, current_app, flash, redirect, request, url_for
from flask_babel import gettext as _
from flask_login import current_user

from splent_framework.services.service_locator import service_proxy

# The admin screens of events and editions, as endpoint prefixes. The enforcer
# narrows these and the access policy is registered for each of them.
ADMIN_PREFIXES = ("events.admin", "editions.admin")

# Creating, deleting or flagging an edition as current is site-level: only the
# administrator does it. Editors manage the editions they already run. These
# are left out of STAFF_ENDPOINTS on purpose, so the enforcer and the access
# policy refuse them. The current edition flag of the edit form, and the
# other ways a save of that form could move the current edition, are checked
# by _current_edition_refusal (SAVE_RULES).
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


def _edition(edition_id):
    from splent_io.splent_feature_editions.models import Edition

    return Edition.query.get(edition_id) if edition_id is not None else None


def _as_id(value):
    """*value*, from a form or a URL, as an id, or None when it is not all
    ASCII digits. role_of reads an id with int(), so a value such as "abc"
    or "1.5" must not reach it."""
    text = str(value if value is not None else "").strip()
    return int(text) if text.isascii() and text.isdigit() else None


# ── Checks, one per kind of screen ──────────────────────────────────────
# Each takes the service and the request's view arguments and answers whether
# the current user, already known to hold a role in some edition, may go on.


def _any_edition_role(svc, args):
    # The lists are read-only; rows they cannot edit 403 on click.
    return True


def _may_add_events_to(svc, edition_id, user=None):
    """Whether *user*, the current one unless given, may put an event in
    *edition_id*, the form's value. An event outside any edition is
    site-level, so an empty value is refused, and only the site
    administrator, who never gets here, sends it. A value that is not an id
    is refused too."""
    edition_id = _as_id(edition_id)
    if edition_id is None:
        return False
    return svc.can(current_user if user is None else user, "create_event", edition_id)


def event_editions_for(user, choices):
    """The choices of the events form's edition selector that *user* may
    save an event into, by the rule the checks below apply to that form.

    *choices* holds editions, and None for "No edition". None, which has no
    say, for the site administrator, who saves an event anywhere. For anyone
    else, the editions they may add events to, so "No edition", which is
    site-level, is never among them.
    """
    svc = _svc()
    if svc.is_admin(user):
        return None
    theirs = set(svc.editions_for(user))
    return [
        choice
        for choice in choices
        if choice is not None
        and choice.id in theirs
        and _may_add_events_to(svc, choice.id, user)
    ]


def _form_keeps_the_author(*allowed):
    """Whether the form leaves the author alone, sending no created_by or one
    of *allowed*. Only the site administrator, who never gets here, says who
    wrote an event."""
    if "created_by" not in request.form:
        return True
    return (request.form.get("created_by") or "").strip() in allowed


def _saving(endpoint, args):
    """Whether the request being served is the save *args* name on
    *endpoint*, a POST to that screen for that object. Only then does a
    check read the form, so the access policy, which asks a check about a
    row of a list while another request is served, gets what the screen
    lets the account open, and never reads a form sent to another screen."""
    return (
        request.method == "POST"
        and request.endpoint == endpoint
        and dict(request.view_args or {}) == dict(args)
    )


def _new_event(svc, args):
    if request.method == "GET":
        return True  # the form lets them choose one of their editions
    # An empty one leaves it to signals.py, which stamps the account adding it.
    if not _form_keeps_the_author("", str(current_user.id)):
        return False
    return _may_add_events_to(svc, (request.form.get("edition_id") or "").strip())


def _edit_event(svc, args, user=None):
    """Editing asks for edit_event on the event's current edition. A save
    keeps the event's author. When the form also moves the event, the
    destination asks for what adding an event there asks for, so nobody
    moves an event into an edition they do not work on, or out of every
    edition."""
    user = current_user if user is None else user
    event = _event(args.get("event_id"))
    if event is None:
        return True  # let the view 404
    if not svc.can(user, "edit_event", event.edition_id, obj=event):
        return False
    if not _saving("events.admin_edit", args):
        return True
    if not _form_keeps_the_author(str(event.created_by or "")):
        return False
    if "edition_id" not in request.form:
        return True  # the event stays where it is
    destination = (request.form.get("edition_id") or "").strip()
    if destination == str(event.edition_id or ""):
        return True
    return _may_add_events_to(svc, destination, user)


# It reads the event the view arguments name, and the form only on that
# event's own save, so the access policy runs it to answer for one event
# (staff_of_some_edition).
_edit_event.event_only = True


def _on_the_event(action):
    def check(svc, args, user=None):
        event = _event(args.get("event_id"))
        if event is None:
            return True  # let the view 404
        user = current_user if user is None else user
        return svc.can(user, action, event.edition_id, obj=event)

    # It reads nothing but the event the view arguments name, so the access
    # policy runs it to answer for one event (staff_of_some_edition).
    check.event_only = True
    return check


def _on_the_edition(action):
    def check(svc, args, user=None):
        edition_id = _as_id(args.get("edition_id"))
        if edition_id is None:
            return False
        return svc.can(current_user if user is None else user, action, edition_id)

    # It reads nothing but the edition the view arguments name, so the
    # access policy runs it to answer for one edition (staff_of_some_edition).
    check.edition_only = True
    return check


# The gallery, the posters and the sponsors are the edition's own page, like
# the name, dates and venue admin_edit changes, so they ask for the same
# capability, manage_edition, which only the editor of that edition has.
# admin_edit asks for it to open the form, and SAVE_RULES check a save
# further.
_manage_the_edition = _on_the_edition("manage_edition")


def _id(edition):
    return edition.id if edition is not None else None


def _save_reader():
    """editions' edition_form_data and EditionsService.current_if_saved,
    which splent_feature_editions has since 0.2.0, or None, with the reason
    logged, when the installed version is older and lacks them."""
    try:
        from splent_io.splent_feature_editions.routes import edition_form_data

        current_if_saved = service_proxy("EditionsService").current_if_saved
    except (ImportError, AttributeError):
        current_app.logger.error(
            "splent_feature_edition_staff needs splent_feature_editions 0.2.0 "
            "or later, which has edition_form_data and "
            "EditionsService.current_if_saved. The installed version lacks "
            "them, so every save of an edition by its staff is refused."
        )
        return None
    return edition_form_data, current_if_saved


def _current_edition_refusal(svc, args):
    """Why a save of the edition form is refused, or None to let it through.

    Saying which edition is current is site-level, as admin_set_current
    is, so the save must leave the current edition where it is, read from
    the form as the editions view saves it. The flag must be the edition's
    own. The flagged edition may not be unpublished, as that hands the site
    to another edition whatever the dates say. Any other change to what
    EditionsService.current() reads, whether the edition is published, its
    start date or its number, is allowed when current() returns the same
    edition before and after it, which the service works out without saving
    anything. With a version of editions too old to work that out, the save
    gets 403.

    This check and the view's save are separate statements with no lock
    held between them, so a change another request commits in between goes
    unseen. The README says what that allows.
    """
    edition = _edition(_as_id(args.get("edition_id")))
    if edition is None:
        return None  # let the view 404
    reader = _save_reader()
    if reader is None:
        abort(403)
    edition_form_data, current_if_saved = reader
    data = edition_form_data(request.form)
    if data["is_current"] != bool(edition.is_current):
        return _(
            "Nothing was saved. Your account does not change which edition is "
            "current, and this form would have changed the current edition "
            "flag, perhaps because it was opened before the flag moved. The "
            "form now shows the edition as it is."
        )
    if edition.is_current and edition.published and not data["published"]:
        return _(
            "Nothing was saved. This edition is flagged as the current one, "
            "and your account does not unpublish it."
        )
    before = _id(service_proxy("EditionsService").current())
    if _id(current_if_saved(edition, data)) != before:
        return _(
            "Nothing was saved. With these changes another edition would be "
            "current, and your account does not change which edition is "
            "current."
        )
    return None


# Every screen the staff of an edition may open, with the check the enforcer
# runs before it. The access policy answers for exactly these endpoints. Read
# only, since a screen added here at run time would open it to every staff
# member of every edition.
STAFF_ENDPOINTS = MappingProxyType(
    {
        # Events admin
        "events.admin_index": _any_edition_role,
        "events.admin_new": _new_event,
        "events.admin_edit": _edit_event,
        "events.admin_move": _on_the_event("edit_event"),
        "events.admin_delete": _on_the_event("delete_event"),
        # Editions admin
        "editions.admin_index": _any_edition_role,
        "editions.admin_edit": _manage_the_edition,
        # The one way the staff of an edition take events out of the site
        # level, on purpose. The editor attaches the events with no edition
        # dated within it, and they are the edition's from then on.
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


# What a save must also keep on a screen in STAFF_ENDPOINTS, checked after
# the screen's own check passes. Each answers None to let the save through
# or the reason it is refused. The account may open the form and only that
# save is refused, so the enforcer flashes the reason and sends the save
# back to the form, which shows what is stored, instead of a bare 403.
SAVE_RULES = MappingProxyType(
    {
        "editions.admin_edit": _current_edition_refusal,
    }
)


def staff_of_some_edition(user, endpoint, view_args):
    """Access policy for the events and editions admin.

    None for the site administrator, before any query, so the roles let them
    in even when the staff table cannot be read. For a screen in
    STAFF_ENDPOINTS whose check reads nothing but the edition, asked with
    view_args that name one, what that check answers for the account, so a
    button on the row of an edition, which has_role asks with that edition,
    is drawn exactly when its screen opens for it. For a screen whose check
    reads the event, asked with view_args that name one, what the check the
    enforcer runs there answers for the account, so a button on the row of
    an event is drawn exactly when its screen opens for it. For the other
    screens in STAFF_ENDPOINTS, and for those asked with no edition or
    event, True for an account that holds a role in some edition and False
    for one that holds none. False for every other screen, which the
    enforcer keeps for the site administrator, so has_role answers as the
    enforcer will for a link or a control that asks for one of them. What
    else the account may do in each edition is the enforcer's business.
    """
    svc = _svc()
    if svc.is_admin(user):
        return None
    check = STAFF_ENDPOINTS.get(endpoint)
    if check is None:
        return False
    if getattr(check, "edition_only", False) and "edition_id" in view_args:
        return bool(check(svc, view_args, user))
    if getattr(check, "event_only", False) and "event_id" in view_args:
        return bool(check(svc, view_args, user))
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
    view_args = request.view_args or {}
    check = STAFF_ENDPOINTS.get(endpoint)
    if check is None or not check(svc, view_args):
        abort(403)
    rule = SAVE_RULES.get(endpoint)
    if rule is not None and request.method == "POST":
        reason = rule(svc, view_args)
        if reason:
            flash(reason, "danger")
            return redirect(url_for(endpoint, **view_args))
    return None


def install(app):
    app.before_request(enforce_edition_scope)
