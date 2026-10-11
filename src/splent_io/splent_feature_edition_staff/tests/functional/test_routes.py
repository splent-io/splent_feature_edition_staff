"""Functional tests for the edition-scoped roles: each test resets the DB and
makes only a few requests, so it exercises the enforcer and the created_by
stamping directly through HTTP without hitting the test-client's Flask-Login
degradation that shows up over many requests in one process."""

from datetime import date

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_events.models import Event
from splent_io.splent_feature_edition_staff.services import EditionStaffService


def _setup(app):
    """Two editions, one user per role on edition A. Returns ids."""
    with app.app_context():
        a = Edition(
            name="Edition A",
            slug="edition-a",
            starts_on=date(2091, 11, 1),
            ends_on=date(2091, 11, 3),
            published=True,
        )
        b = Edition(
            name="Edition B",
            slug="edition-b",
            starts_on=date(2092, 11, 1),
            ends_on=date(2092, 11, 3),
            published=True,
        )
        db.session.add_all([a, b])
        db.session.commit()
        svc = EditionStaffService()
        ids = {"A": a.id, "B": b.id}
        for role in ("editor", "author", "contributor"):
            u = User(
                email=f"{role}@test.local",
                password="secret123",
                active=True,
                role="user",
            )
            db.session.add(u)
            db.session.commit()
            svc.assign(u.id, a.id, role)
            ids[role] = u.id
        stranger = User(
            email="stranger@test.local", password="secret123", active=True, role="user"
        )
        db.session.add(stranger)
        db.session.commit()
        ids["stranger"] = stranger.id
        return ids


def _as(client, uid):
    with client.session_transaction() as s:
        s["_user_id"] = str(uid)
        s["_fresh"] = True
    return client


def _login_required_or_skip(client):
    if client.get("/admin/staff").status_code not in (302, 401, 403, 200):
        pytest.skip("admin not gated as expected in this product")


def test_editor_manages_own_edition_only(test_client):
    ids = _setup(test_client.application)
    c = _as(test_client, ids["editor"])
    # create an event in edition A → allowed
    r = c.post(
        "/admin/events/new",
        data={
            "title": "E1",
            "kind": "talk",
            "edition_id": str(ids["A"]),
            "order": "0",
            "published": "on",
        },
    )
    assert r.status_code in (302, 200)
    with test_client.application.app_context():
        assert Event.query.filter_by(title="E1").first() is not None, (
            "editor could not create in A"
        )
    # edition B is off limits
    assert (
        _as(test_client, ids["editor"])
        .get(f"/admin/editions/{ids['B']}/staff")
        .status_code
        == 403
    )
    r = _as(test_client, ids["editor"]).post(
        "/admin/events/new",
        data={"title": "E2", "kind": "talk", "edition_id": str(ids["B"]), "order": "0"},
    )
    with test_client.application.app_context():
        assert Event.query.filter_by(title="E2").first() is None, (
            "editor created in B (should be blocked)"
        )


def test_author_owns_and_cannot_touch_edition_or_others(test_client):
    ids = _setup(test_client.application)
    # author creates their own event → stamped as theirs
    r = _as(test_client, ids["author"]).post(
        "/admin/events/new",
        data={
            "title": "A1",
            "kind": "talk",
            "edition_id": str(ids["A"]),
            "order": "0",
            "published": "on",
        },
    )
    assert r.status_code in (302, 200)
    with test_client.application.app_context():
        ev = Event.query.filter_by(title="A1").first()
        assert ev is not None and ev.created_by == ids["author"], (
            "created_by not stamped to author"
        )
        # an event owned by someone else
        other = Event(
            title="Others",
            slug="others",
            edition_id=ids["A"],
            created_by=ids["editor"],
            published=True,
        )
        db.session.add(other)
        db.session.commit()
        other_id = other.id
    # author cannot edit the other person's event
    assert (
        _as(test_client, ids["author"])
        .post(
            f"/admin/events/{other_id}/edit",
            data={
                "title": "hax",
                "kind": "talk",
                "edition_id": str(ids["A"]),
                "order": "0",
            },
        )
        .status_code
        == 403
    )
    # author cannot edit the edition entity
    assert (
        _as(test_client, ids["author"])
        .get(f"/admin/editions/{ids['A']}/edit")
        .status_code
        == 403
    )


def test_contributor_events_are_forced_to_draft(test_client):
    ids = _setup(test_client.application)
    # contributor asks to publish → stored as a draft anyway
    r = _as(test_client, ids["contributor"]).post(
        "/admin/events/new",
        data={
            "title": "C1",
            "kind": "talk",
            "edition_id": str(ids["A"]),
            "order": "0",
            "published": "on",
        },
    )
    assert r.status_code in (302, 200)
    with test_client.application.app_context():
        ev = Event.query.filter_by(title="C1").first()
        assert ev is not None and ev.created_by == ids["contributor"]
        assert ev.published is False, "contributor event should be a draft"
        cid = ev.id
    # contributor cannot delete
    assert (
        _as(test_client, ids["contributor"])
        .post(f"/admin/events/{cid}/delete", data={})
        .status_code
        == 403
    )


def test_user_without_a_role_is_blocked(test_client):
    ids = _setup(test_client.application)
    assert _as(test_client, ids["stranger"]).get("/admin/events").status_code == 403
    assert _as(test_client, ids["stranger"]).get("/admin/staff").status_code == 403
    assert (
        _as(test_client, ids["stranger"])
        .get(f"/admin/editions/{ids['A']}/staff")
        .status_code
        == 403
    )
