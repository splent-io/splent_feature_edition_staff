"""A deactivated account manages no staff, even with its session still live.

The staff screens and the Edition staff link asked for a login and for the
administrator or an editor, but not for an active account, so a deactivated
editor whose session was still live could assign and revoke staff and create
accounts. auth's user loader ends such a session, so over HTTP the account is
sent to log in; these tests sign the account in directly and dispatch the
views, as a product whose sign-in keeps the session would serve them.

The enforcer refuses such an account in the events and editions admin too,
so a version of those features whose screens only ask for a login is covered
as well.
"""

from datetime import date

import pytest
from flask_login import login_user
from werkzeug.exceptions import Forbidden

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.enforcer import enforce_edition_scope
from splent_io.splent_feature_edition_staff.hooks import staff_admin_link
from splent_io.splent_feature_edition_staff.models import EditionStaff
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition

NEWCOMER = "newcomer-inactive@test.local"

# Every staff screen, as (method, url with {A} for the edition and {author}
# for a member of its staff, form, what an active editor gets back).
SCREENS = [
    ("GET", "/admin/staff", None, 200),
    ("GET", "/admin/editions/{A}/staff", None, 200),
    (
        "POST",
        "/admin/editions/{A}/staff/assign",
        {"email": NEWCOMER, "role": "author", "password": "secret123"},
        302,
    ),
    ("POST", "/admin/editions/{A}/staff/{author}/revoke", {}, 302),
]


def _setup(app):
    """Edition A with an author, and an editor and an administrator of each
    state, active and deactivated."""
    with app.app_context():
        edition = Edition(
            name="Edition A",
            slug="inactive-edition-a",
            starts_on=date(2095, 11, 1),
            ends_on=date(2095, 11, 3),
            published=True,
        )
        db.session.add(edition)
        db.session.commit()
        ids = {"A": edition.id}
        service = EditionStaffService()
        for key, role, active, edition_role in (
            ("editor", "user", True, "editor"),
            ("inactive_editor", "user", False, "editor"),
            ("admin", "admin", True, None),
            ("inactive_admin", "admin", False, None),
            ("author", "user", True, "author"),
        ):
            user = User(
                email=f"{key.replace('_', '-')}-staff@test.local",
                password="secret123",
                active=active,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            if edition_role:
                service.assign(user.id, edition.id, edition_role)
            ids[key] = user.id
        return ids


def _dispatch(app, ids, key, method, url, form):
    """The view's answer for ``key``, signed in without the user loader."""
    url = url.format(**ids)
    with app.test_request_context(url, method=method, data=form or {}):
        login_user(db.session.get(User, ids[key]))
        try:
            return app.make_response(app.dispatch_request()).status_code
        except Forbidden:
            return 403


def _ids(screen):
    return f"{screen[0]} {screen[1]}"


@pytest.mark.parametrize("key", ["inactive_editor", "inactive_admin"])
@pytest.mark.parametrize("screen", SCREENS, ids=_ids)
def test_a_deactivated_account_is_refused_the_staff_screens(test_client, screen, key):
    app = test_client.application
    ids = _setup(app)
    method, url, form, _ = screen
    assert _dispatch(app, ids, key, method, url, form) == 403
    with app.app_context():
        # Nothing was assigned, revoked or created on the way to the 403.
        assert User.query.filter_by(email=NEWCOMER).first() is None
        assert EditionStaff.query.filter_by(user_id=ids["author"]).count() == 1


@pytest.mark.parametrize("key", ["editor", "admin"])
@pytest.mark.parametrize("screen", SCREENS, ids=_ids)
def test_an_active_editor_or_admin_opens_the_staff_screens(test_client, screen, key):
    app = test_client.application
    ids = _setup(app)
    method, url, form, expected = screen
    assert _dispatch(app, ids, key, method, url, form) == expected


@pytest.mark.parametrize(
    "key, offered",
    [
        ("editor", True),
        ("admin", True),
        ("inactive_editor", False),
        ("inactive_admin", False),
    ],
)
def test_the_staff_manager_is_offered_only_to_an_active_account(
    test_client, key, offered
):
    app = test_client.application
    ids = _setup(app)
    with app.test_request_context():
        user = db.session.get(User, ids[key])
        assert EditionStaffService().manages_staff_anywhere(user) is offered
        login_user(user)
        assert ("/admin/staff" in staff_admin_link()) is offered


@pytest.mark.parametrize(
    "key, refused",
    [
        ("inactive_editor", True),
        ("inactive_admin", True),
        ("editor", False),
        ("admin", False),
    ],
)
@pytest.mark.parametrize("url", ["/admin/events", "/admin/editions"])
def test_the_enforcer_refuses_a_deactivated_account(test_client, url, key, refused):
    """Asked of the hook itself, ahead of any view, as it is asked before a
    screen that only checks for a login."""
    app = test_client.application
    ids = _setup(app)
    with app.test_request_context(url):
        login_user(db.session.get(User, ids[key]))
        if refused:
            with pytest.raises(Forbidden):
                enforce_edition_scope()
        else:
            assert enforce_edition_scope() is None
