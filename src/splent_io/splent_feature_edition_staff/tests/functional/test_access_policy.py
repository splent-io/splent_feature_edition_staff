"""The staff of an edition get past the panel role of the events and editions
admin, and no further than their edition.

Those screens ask for a panel role, and the staff of an edition have the
plain account role "user". The access policy this feature registers lets them
past that gate; the enforcer still narrows them to their own edition, and
every other panel screen keeps refusing them.
"""

from datetime import date

import pytest
from flask import url_for
from flask_login import login_user

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.enforcer import staff_of_some_edition
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition


def _setup(app):
    """Two editions, an editor of the first, a stranger and the site admin."""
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
        for key, role in (("editor", "user"), ("stranger", "user"), ("admin", "admin")):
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


def test_the_policy_answers_only_for_the_staff_of_an_edition(test_client):
    ids = _setup(test_client.application)
    with test_client.application.test_request_context():
        for key, expected in (("editor", True), ("stranger", None), ("admin", None)):
            user = db.session.get(User, ids[key])
            assert staff_of_some_edition(user, "events.admin_index", {}) is expected
