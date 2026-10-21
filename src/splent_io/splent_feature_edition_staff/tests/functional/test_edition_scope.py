"""What each role of an edition opens in the events and editions admin.

Over HTTP, so the screen's own gate, with this feature's access policy, and
the enforcer both answer, as they do for a visitor. Each case is one request
on a fresh database. The tables below are written out by hand from the role
table in the README, so they check the enforcer instead of repeating it.
"""

from datetime import date

import pytest
from flask import request
from flask_login import login_user
from werkzeug.exceptions import Forbidden
from werkzeug.routing import Rule

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.enforcer import enforce_edition_scope
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_events.models import Event

EVENT = {"title": "Written by the staff", "kind": "talk", "group": "workshop"}

# Every admin screen of events and editions, as (method, rule, the values of
# the rule's arguments, form, what an author of edition A gets, what a
# contributor of edition A gets). "own" is an event of edition A the account
# wrote, "other" one of edition A someone else wrote, "in_b" one of edition B.
SCREENS = [
    ("GET", "/admin/events", {}, None, 200, 200),
    ("GET", "/admin/events/new", {}, None, 200, 200),
    ("POST", "/admin/events/new", {}, {**EVENT, "edition_id": "A"}, 302, 302),
    ("POST", "/admin/events/new", {}, {**EVENT, "edition_id": "B"}, 403, 403),
    ("POST", "/admin/events/new", {}, EVENT, 403, 403),
    ("GET", "/admin/events/<int:event_id>/edit", {"event_id": "own"}, None, 200, 200),
    ("GET", "/admin/events/<int:event_id>/edit", {"event_id": "other"}, None, 403, 403),
    ("GET", "/admin/events/<int:event_id>/edit", {"event_id": "in_b"}, None, 403, 403),
    ("POST", "/admin/events/<int:event_id>/edit", {"event_id": "own"}, EVENT, 302, 302),
    (
        "POST",
        "/admin/events/<int:event_id>/edit",
        {"event_id": "other"},
        EVENT,
        403,
        403,
    ),
    ("POST", "/admin/events/<int:event_id>/move", {"event_id": "own"}, EVENT, 302, 302),
    (
        "POST",
        "/admin/events/<int:event_id>/move",
        {"event_id": "other"},
        EVENT,
        403,
        403,
    ),
    ("POST", "/admin/events/<int:event_id>/delete", {"event_id": "own"}, {}, 302, 403),
    (
        "POST",
        "/admin/events/<int:event_id>/delete",
        {"event_id": "other"},
        {},
        403,
        403,
    ),
    ("GET", "/admin/editions", {}, None, 200, 200),
    ("GET", "/admin/editions/new", {}, None, 403, 403),
    ("POST", "/admin/editions/new", {}, {"name": "Another"}, 403, 403),
    (
        "GET",
        "/admin/editions/<int:edition_id>/edit",
        {"edition_id": "A"},
        None,
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/edit",
        {"edition_id": "A"},
        {"name": "Renamed"},
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/current",
        {"edition_id": "A"},
        {},
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/adopt",
        {"edition_id": "A"},
        {},
        403,
        403,
    ),
    (
        "GET",
        "/admin/editions/<int:edition_id>/photos",
        {"edition_id": "A"},
        None,
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/photos/attach",
        {"edition_id": "A"},
        {},
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/photos/<int:media_id>/detach",
        {"edition_id": "A", "media_id": 1},
        {},
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/photos/reorder",
        {"edition_id": "A"},
        {"order": ""},
        403,
        403,
    ),
    (
        "GET",
        "/admin/editions/<int:edition_id>/sponsors",
        {"edition_id": "A"},
        None,
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/sponsors/attach",
        {"edition_id": "A"},
        {},
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/sponsors/<int:partner_id>/detach",
        {"edition_id": "A", "partner_id": 1},
        {},
        403,
        403,
    ),
    (
        "POST",
        "/admin/editions/<int:edition_id>/delete",
        {"edition_id": "A"},
        {},
        403,
        403,
    ),
]

# The gallery, posters and sponsors screens, and what the editor of edition A
# gets back on edition A. On edition B the answer is 403.
GALLERY_AND_SPONSORS = [
    ("GET", "/admin/editions/<int:edition_id>/photos", {}, None, 200),
    ("POST", "/admin/editions/<int:edition_id>/photos/attach", {}, {}, 302),
    (
        "POST",
        "/admin/editions/<int:edition_id>/photos/<int:media_id>/detach",
        {"media_id": 1},
        {},
        302,
    ),
    ("POST", "/admin/editions/<int:edition_id>/photos/reorder", {}, {"order": ""}, 204),
    ("GET", "/admin/editions/<int:edition_id>/sponsors", {}, None, 200),
    ("POST", "/admin/editions/<int:edition_id>/sponsors/attach", {}, {}, 302),
    (
        "POST",
        "/admin/editions/<int:edition_id>/sponsors/<int:partner_id>/detach",
        {"partner_id": 1},
        {},
        302,
    ),
]


def _setup(app):
    """Editions A and B, an editor, an author and a contributor of A, and the
    events the cases point at."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2093), ("B", 2094)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"scope-edition-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                published=True,
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        service = EditionStaffService()
        for role in ("editor", "author", "contributor"):
            user = User(
                email=f"{role}-scope@test.local",
                password="secret123",
                active=True,
                role="user",
            )
            db.session.add(user)
            db.session.commit()
            service.assign(user.id, ids["A"], role)
            ids[role] = user.id
        for key, edition, owner in (
            ("author_own", "A", "author"),
            ("contributor_own", "A", "contributor"),
            ("other", "A", "editor"),
            ("in_b", "B", None),
        ):
            event = Event(
                title=f"Event {key}",
                slug=f"scope-event-{key.replace('_', '-')}",
                kind="talk",
                edition_id=ids[edition],
                created_by=ids[owner] if owner else None,
            )
            db.session.add(event)
            db.session.commit()
            ids[key] = event.id
        return ids


def _as(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    return client


def _bind(value, ids, role):
    """The id a case names: an edition, an event, or a literal number."""
    if value == "own":
        return ids[f"{role}_own"]
    return ids[value] if isinstance(value, str) else value


def _request(client, ids, role, method, rule, args, form):
    url = rule
    for name, value in args.items():
        url = url.replace(f"<int:{name}>", str(_bind(value, ids, role)))
    client = _as(client, ids[role])
    if method == "GET":
        return client.get(url)
    data = dict(form or {})
    if "edition_id" in data:
        data["edition_id"] = str(ids[data["edition_id"]])
    return client.post(url, data=data)


def _case_id(case):
    method, rule, args, form = case[:4]
    parts = [method, rule, *(f"{k}={v}" for k, v in args.items())]
    if method == "POST" and rule == "/admin/events/new":
        parts.append(f"in={form.get('edition_id', 'no edition')}")
    return " ".join(parts)


CASES = [
    pytest.param(role, case, id=f"{role} {_case_id(case)}")
    for case in SCREENS
    for role in ("author", "contributor")
]


@pytest.mark.parametrize("role, case", CASES)
def test_what_an_author_and_a_contributor_open(test_client, role, case):
    method, rule, args, form, author, contributor = case
    ids = _setup(test_client.application)
    expected = author if role == "author" else contributor
    response = _request(test_client, ids, role, method, rule, args, form)
    assert response.status_code == expected
    if expected == 302:
        assert "login" not in response.headers["Location"]


@pytest.mark.parametrize("edition, ok", [("A", True), ("B", False)])
@pytest.mark.parametrize(
    "case", GALLERY_AND_SPONSORS, ids=[f"{c[0]} {c[1]}" for c in GALLERY_AND_SPONSORS]
)
def test_the_editor_manages_the_gallery_and_sponsors_of_their_edition_only(
    test_client, case, edition, ok
):
    method, rule, args, form, expected = case
    ids = _setup(test_client.application)
    args = {"edition_id": edition, **args}
    response = _request(test_client, ids, "editor", method, rule, args, form)
    assert response.status_code == (expected if ok else 403)


def test_every_admin_screen_has_a_case(test_app):
    """A screen events or editions adds shows up here until it is decided."""
    served = {
        (method, rule.rule)
        for rule in test_app.url_map.iter_rules()
        if rule.endpoint.startswith(("events.admin", "editions.admin"))
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    assert served == {(case[0], case[1]) for case in SCREENS}


# The screens that read the edition from the URL, written out by hand. Their
# rules only match digits, so the values below reach the checks only from a
# rule that matches more, such as one a later version of editions declares.
EDITION_IN_THE_URL = [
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


@pytest.mark.parametrize("value", ["abc", "1.5", "\u00b2"])
@pytest.mark.parametrize("endpoint", EDITION_IN_THE_URL)
def test_an_edition_in_the_url_that_is_not_an_id_is_refused(
    test_client, endpoint, value
):
    """Asked of the hook itself with a rule that matches any value, since the
    app's own rules turn such a URL into a 404 before the hook runs."""
    app = test_client.application
    ids = _setup(app)
    with app.test_request_context(f"/admin/editions/{value}/screen"):
        request.url_rule = Rule(
            "/admin/editions/<edition_id>/screen", endpoint=endpoint
        )
        request.view_args = {"edition_id": value}
        login_user(db.session.get(User, ids["editor"]))
        with pytest.raises(Forbidden):
            enforce_edition_scope()
