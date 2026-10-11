"""Integration tests: assignment, uniqueness and edition scoping against the DB."""

from datetime import date
from types import SimpleNamespace

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_edition_staff.models import EditionStaff
from splent_io.splent_feature_edition_staff.services import EditionStaffService


def _user(email):
    u = User(email=email, password="secret123", active=True, role="user")
    db.session.add(u)
    db.session.commit()
    return u


def _edition(name, year):
    e = Edition(
        name=name,
        slug=name.lower().replace(" ", "-"),
        starts_on=date(year, 11, 1),
        ends_on=date(year, 11, 2),
        published=True,
    )
    db.session.add(e)
    db.session.commit()
    return e


def test_assign_is_idempotent_and_scoped(test_client):
    with test_client.application.app_context():
        svc = EditionStaffService()
        u = _user("editor@example.org")
        a = _edition("Edition Ten", 2081)
        b = _edition("Edition Twenty", 2082)
        who = SimpleNamespace(id=u.id, is_authenticated=True)

        svc.assign(u.id, a.id, "author")
        svc.assign(u.id, a.id, "editor")  # re-assign updates the role, no duplicate
        assert EditionStaff.query.filter_by(user_id=u.id).count() == 1
        assert svc.role_of(who, a.id) == "editor"

        svc.assign(u.id, b.id, "contributor")
        assert sorted(svc.editions_for(who)) == sorted([a.id, b.id])

        svc.revoke(u.id, a.id)
        assert svc.role_of(who, a.id) is None
        assert svc.role_of(who, b.id) == "contributor"
