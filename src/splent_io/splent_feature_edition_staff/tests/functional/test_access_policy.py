"""The staff of an edition get past the panel role of the events and editions
admin, and no further than their edition.

Those screens ask for a panel role, and the staff of an edition have the
plain account role "user". The access policy this feature registers lets them
past that gate on the screens the enforcer decides for them, and refuses
there a panel account that holds no edition role, which the enforcer would
refuse anyway. Every other screen under the same prefixes it refuses to all
but the site administrator, as the enforcer does. The enforcer narrows the
staff to their own edition and refuses every screen it has not decided, and
every other panel screen keeps refusing them.
"""

from datetime import date
from types import MappingProxyType

import pytest
from flask import request, url_for
from flask_login import login_user
from werkzeug.exceptions import Forbidden
from werkzeug.routing import Rule

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff import enforcer
from splent_io.splent_feature_edition_staff.enforcer import (
    ADMIN_ONLY_ENDPOINTS,
    ADMIN_PREFIXES,
    STAFF_ENDPOINTS,
    staff_of_some_edition,
)
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition


def _setup(app):
    """Two editions, an editor of the first, a stranger, a panel account with
    the staff role and no edition, and the site admin."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2091), ("B", 2092)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"edition-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                published=True,
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        for key, role in (
            ("editor", "user"),
            ("stranger", "user"),
            ("staff", "staff"),
            ("admin", "admin"),
        ):
            user = User(
                email=f"{key}-policy@test.local",
                password="secret123",
                active=True,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            ids[key] = user.id
        EditionStaffService().assign(ids["editor"], ids["A"], "editor")
        return ids


def _as(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    return client


def _dashboard_url(app):
    if "admin.dashboard" not in app.view_functions:
        pytest.skip("the product under test has no admin dashboard")
    with app.test_request_context():
        return url_for("admin.dashboard")


def _unreadable(self, user):
    raise RuntimeError("the edition_staff table cannot be read")


def _enforcer(app):
    """The before_request hook this feature installed on the app."""
    hooks = [
        hook
        for hook in app.before_request_funcs.get(None, [])
        if getattr(hook, "__module__", "") == enforcer.__name__
    ]
    assert len(hooks) == 1, hooks
    return hooks[0]


def test_the_editor_opens_the_events_admin(test_client):
    ids = _setup(test_client.application)
    assert _as(test_client, ids["editor"]).get("/admin/events").status_code == 200


def test_the_editor_opens_their_own_edition(test_client):
    ids = _setup(test_client.application)
    response = _as(test_client, ids["editor"]).get(f"/admin/editions/{ids['A']}/edit")
    assert response.status_code == 200


def test_the_editor_is_refused_another_edition(test_client):
    ids = _setup(test_client.application)
    response = _as(test_client, ids["editor"]).get(f"/admin/editions/{ids['B']}/edit")
    assert response.status_code == 403


def test_the_editor_is_refused_the_rest_of_the_panel(test_client):
    app = test_client.application
    ids = _setup(app)
    response = _as(test_client, ids["editor"]).get(_dashboard_url(app))
    assert response.status_code == 403


def test_the_editor_sees_the_events_and_editions_links(test_client):
    from splent_io.splent_feature_editions.hooks import editions_admin_link
    from splent_io.splent_feature_events.hooks import events_admin_link

    ids = _setup(test_client.application)
    with test_client.application.test_request_context():
        login_user(db.session.get(User, ids["editor"]))
        assert "/admin/events" in events_admin_link()
        assert "/admin/editions" in editions_admin_link()


def test_an_account_without_an_edition_role_is_refused(test_client):
    ids = _setup(test_client.application)
    assert _as(test_client, ids["stranger"]).get("/admin/events").status_code == 403


def test_the_site_admin_gets_everywhere(test_client):
    app = test_client.application
    ids = _setup(app)
    for url in (
        "/admin/events",
        f"/admin/editions/{ids['A']}/edit",
        f"/admin/editions/{ids['B']}/edit",
        _dashboard_url(app),
    ):
        assert _as(test_client, ids["admin"]).get(url).status_code == 200, url


# The screens the enforcer decides for the staff of an edition, written out
# by hand, and some it does not: the site-level ones and a screen events or
# editions might add later.
DECIDED = [
    "events.admin_index",
    "events.admin_new",
    "events.admin_edit",
    "events.admin_move",
    "events.admin_delete",
    "editions.admin_index",
    "editions.admin_edit",
    "editions.admin_adopt",
    "editions.admin_photos",
    "editions.admin_photos_attach",
    "editions.admin_photos_detach",
    "editions.admin_photos_reorder",
    "editions.admin_sponsors",
    "editions.admin_sponsors_attach",
    "editions.admin_sponsors_detach",
]
UNDECIDED = [
    "editions.admin_new",
    "editions.admin_delete",
    "editions.admin_set_current",
    "events.admin_bulk_import",
    "editions.admin_export",
]


@pytest.mark.parametrize("endpoint", DECIDED)
def test_the_policy_answers_for_the_screens_the_enforcer_decides(test_client, endpoint):
    ids = _setup(test_client.application)
    with test_client.application.test_request_context():
        for key, expected in (
            ("editor", True),
            ("stranger", False),
            ("staff", False),
            ("admin", None),
        ):
            user = db.session.get(User, ids[key])
            assert staff_of_some_edition(user, endpoint, {}) is expected, key


# The screens whose check reads nothing but the edition, and who of the
# accounts of _setup opens each for edition A, which the editor edits.
ONE_EDITION = [
    "editions.admin_edit",
    "editions.admin_adopt",
    "editions.admin_photos",
    "editions.admin_photos_attach",
    "editions.admin_photos_detach",
    "editions.admin_photos_reorder",
    "editions.admin_sponsors",
    "editions.admin_sponsors_attach",
    "editions.admin_sponsors_detach",
]


@pytest.mark.parametrize("endpoint", ONE_EDITION)
def test_the_policy_answers_for_the_edition_it_is_asked_about(test_client, endpoint):
    """Asked with view_args that name an edition, as a button on the row of
    that edition asks, the policy answers as the screen's check does for it,
    so the editor of A opens the screen for A and not for B."""
    ids = _setup(test_client.application)
    with test_client.application.test_request_context():
        for key, a, b in (
            ("editor", True, False),
            ("stranger", False, False),
            ("staff", False, False),
            ("admin", None, None),
        ):
            user = db.session.get(User, ids[key])
            for edition, expected in (("A", a), ("B", b)):
                view_args = {"edition_id": ids[edition]}
                answer = staff_of_some_edition(user, endpoint, view_args)
                assert answer is expected, (key, edition)


@pytest.mark.parametrize("endpoint", sorted(set(DECIDED) - set(ONE_EDITION)))
def test_the_policy_answers_for_some_edition_on_the_other_screens(
    test_client, endpoint
):
    """A screen whose check reads more than the edition, an event or the
    form, is left to the enforcer, so naming an edition changes nothing."""
    ids = _setup(test_client.application)
    with test_client.application.test_request_context():
        user = db.session.get(User, ids["editor"])
        for edition in ("A", "B"):
            view_args = {"edition_id": ids[edition]}
            assert staff_of_some_edition(user, endpoint, view_args) is True


@pytest.mark.parametrize("endpoint", UNDECIDED)
def test_the_policy_keeps_every_other_screen_for_the_site_admin(test_client, endpoint):
    """As the enforcer does, so has_role answers False for a link or a
    control that asks for one of them."""
    ids = _setup(test_client.application)
    with test_client.application.test_request_context():
        for key, expected in (
            ("editor", False),
            ("stranger", False),
            ("staff", False),
            ("admin", None),
        ):
            user = db.session.get(User, ids[key])
            assert staff_of_some_edition(user, endpoint, {}) is expected, key


def test_the_policy_reads_nothing_for_the_site_admin(test_client, monkeypatch):
    ids = _setup(test_client.application)
    monkeypatch.setattr(EditionStaffService, "editions_for", _unreadable)
    with test_client.application.test_request_context():
        admin = db.session.get(User, ids["admin"])
        assert staff_of_some_edition(admin, "events.admin_index", {}) is None


@pytest.mark.parametrize(
    "screen", ["events", "editions", "edit", "photos", "sponsors", "dashboard"]
)
def test_the_site_admin_gets_in_when_the_staff_cannot_be_read(
    test_client, monkeypatch, screen
):
    """A failing query in the policy would refuse, and lock the admin out."""
    app = test_client.application
    ids = _setup(app)
    if screen == "dashboard":
        url = _dashboard_url(app)
    else:
        url = {
            "events": "/admin/events",
            "editions": "/admin/editions",
            "edit": f"/admin/editions/{ids['A']}/edit",
            "photos": f"/admin/editions/{ids['B']}/photos",
            "sponsors": f"/admin/editions/{ids['B']}/sponsors",
        }[screen]
    monkeypatch.setattr(EditionStaffService, "editions_for", _unreadable)
    assert _as(test_client, ids["admin"]).get(url).status_code == 200


def test_a_panel_account_without_an_edition_role_is_refused(test_client):
    ids = _setup(test_client.application)
    for url in ("/admin/events", "/admin/editions"):
        assert _as(test_client, ids["staff"]).get(url).status_code == 403, url


def test_a_panel_account_without_an_edition_role_sees_no_link(test_client):
    from splent_io.splent_feature_editions.hooks import editions_admin_link
    from splent_io.splent_feature_events.hooks import events_admin_link

    ids = _setup(test_client.application)
    with test_client.application.test_request_context():
        login_user(db.session.get(User, ids["staff"]))
        assert events_admin_link() == ""
        assert editions_admin_link() == ""


@pytest.mark.parametrize("endpoint", ["events.admin_later", "editions.admin_later"])
def test_a_screen_the_enforcer_has_not_decided_is_refused(test_client, endpoint):
    """A screen events or editions adds later stays closed to the staff of an
    edition until this feature decides it. Asked of the hook itself, since a
    route cannot be added to an app that has served requests."""
    app = test_client.application
    ids = _setup(app)
    with app.test_request_context("/admin/later"):
        request.url_rule = Rule("/admin/later", endpoint=endpoint)
        request.view_args = {}
        login_user(db.session.get(User, ids["editor"]))
        with pytest.raises(Forbidden):
            _enforcer(app)()


def test_the_site_admin_opens_a_screen_the_enforcer_has_not_decided(test_client):
    app = test_client.application
    ids = _setup(app)
    with app.test_request_context("/admin/later"):
        request.url_rule = Rule("/admin/later", endpoint="events.admin_later")
        request.view_args = {}
        login_user(db.session.get(User, ids["admin"]))
        assert _enforcer(app)() is None


def test_every_served_admin_screen_is_decided_once(test_app):
    """Each screen under ADMIN_PREFIXES is either opened to the staff of an
    edition, with its check, or kept for the site administrator, and nothing
    is listed that is no longer served."""
    served = {
        rule.endpoint
        for rule in test_app.url_map.iter_rules()
        if rule.endpoint.startswith(ADMIN_PREFIXES)
    }
    staff = set(STAFF_ENDPOINTS)
    both = sorted(staff & ADMIN_ONLY_ENDPOINTS)
    assert not both, (
        f"{', '.join(both)} in both STAFF_ENDPOINTS and ADMIN_ONLY_ENDPOINTS "
        "of enforcer.py; keep each screen in one of them"
    )
    undecided = sorted(served - staff - ADMIN_ONLY_ENDPOINTS)
    assert not undecided, (
        f"{', '.join(undecided)} served but not decided; add it to "
        "STAFF_ENDPOINTS in enforcer.py with the check the staff of an edition "
        "need, or to ADMIN_ONLY_ENDPOINTS if only the site administrator opens it"
    )
    gone = sorted((staff | ADMIN_ONLY_ENDPOINTS) - served)
    assert not gone, (
        f"{', '.join(gone)} no longer served; remove it from STAFF_ENDPOINTS or "
        "ADMIN_ONLY_ENDPOINTS in enforcer.py"
    )
    assert served == staff | ADMIN_ONLY_ENDPOINTS


def test_the_staff_screens_cannot_be_changed_at_run_time():
    """A screen added to the table while serving would be opened to the staff
    of every edition with whatever check came with it."""
    assert isinstance(STAFF_ENDPOINTS, MappingProxyType)
    with pytest.raises(TypeError):
        STAFF_ENDPOINTS["events.admin_later"] = lambda svc, args: True
