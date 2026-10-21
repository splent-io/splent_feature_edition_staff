"""Moving an event to another edition, and who wrote it.

The events admin applies every column its form sends, the event's edition and
its author included. The edition selector offers each account the editions it
may add events to, but a form may send any value. The enforcer only asked for
edit_event on the event's current edition, so an author or a contributor of
one edition could move their event into another, or out of every edition, and
anyone who edits an event could name someone else as its author.

Moving an event now asks for what adding one in the destination asks for,
and only the site administrator takes an event out of every edition or names
its author; anyone else who tries gets 403 and nothing of the form is saved.
A contributor still saves their event as a draft, also when they move it to
another edition they contribute to. Over HTTP, so the screen's own gate, this
feature's access policy and the enforcer all answer, as they do for a
visitor.
"""

from datetime import date

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_events.models import Event

# Who edits whose event of edition A, the edition the form moves it to (None
# for "No edition"), what they get back and the edition the event is in
# afterwards. The author and the contributor hold their role in A and C, the
# editor edits A and B.
MOVES = [
    ("author", "author", "A", 302, "A"),
    ("author", "author", "B", 403, "A"),
    ("author", "author", None, 403, "A"),
    ("author", "author", "C", 302, "C"),
    ("contributor", "contributor", "A", 302, "A"),
    ("contributor", "contributor", "B", 403, "A"),
    ("contributor", "contributor", None, 403, "A"),
    ("contributor", "contributor", "C", 302, "C"),
    ("editor", "author", "A", 302, "A"),
    ("editor", "author", "B", 302, "B"),
    ("editor", "author", "C", 403, "A"),
    ("editor", "author", None, 403, "A"),
    ("admin", "author", "B", 302, "B"),
    ("admin", "author", "C", 302, "C"),
    ("admin", "author", None, 302, None),
]

# Who edits whose event of edition A, the author the form names (None for an
# empty field), what they get back and the author the event has afterwards.
EDITED_AUTHORS = [
    ("author", "author", "author", 302, "author"),
    ("author", "author", "editor", 403, "author"),
    ("contributor", "contributor", "author", 403, "contributor"),
    ("editor", "author", "editor", 403, "author"),
    ("editor", "author", None, 403, "author"),
    ("admin", "author", "editor", 302, "editor"),
    ("admin", "author", None, 302, None),
]

# Who adds an event to edition A, the author the form names (None for an
# empty field), what they get back and the author of the new event, if any.
NEW_AUTHORS = [
    ("author", "author", 302, "author"),
    ("author", None, 302, "author"),
    ("author", "editor", 403, None),
    ("contributor", "author", 403, None),
    ("editor", "author", 403, None),
    ("admin", "author", 302, "author"),
]


def _setup(app):
    """Editions A, B and C, an author and a contributor of A and C, an editor
    of A and B, the site administrator, and an unpublished event of edition A
    written by each of the first three."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2096), ("B", 2097), ("C", 2098)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"move-edition-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                published=True,
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        service = EditionStaffService()
        for key, role, editions in (
            ("author", "user", ("A", "C")),
            ("contributor", "user", ("A", "C")),
            ("editor", "user", ("A", "B")),
            ("admin", "admin", ()),
        ):
            user = User(
                email=f"{key}-move@test.local",
                password="secret123",
                active=True,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            for edition in editions:
                service.assign(user.id, ids[edition], key)
            ids[key] = user.id
        for key in ("author", "contributor", "editor"):
            event = Event(
                title=f"Event of the {key}",
                slug=f"move-event-{key}",
                kind="talk",
                edition_id=ids["A"],
                created_by=ids[key],
                published=False,
            )
            db.session.add(event)
            db.session.commit()
            ids[f"{key}_event"] = event.id
        return ids


def _as(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    return client


def _id(ids, key):
    return str(ids[key]) if key else ""


def _event(app, event_id):
    with app.app_context():
        event = db.session.get(Event, event_id)
        return {
            "title": event.title,
            "edition_id": event.edition_id,
            "created_by": event.created_by,
            "published": event.published,
        }


@pytest.mark.parametrize(
    "who, whose, destination, expected, ends_in",
    MOVES,
    ids=[f"{m[0]} moves to {m[2] or 'no edition'}" for m in MOVES],
)
def test_moving_an_event_asks_for_a_role_in_the_destination(
    test_client, who, whose, destination, expected, ends_in
):
    app = test_client.application
    ids = _setup(app)
    event_id = ids[f"{whose}_event"]
    response = _as(test_client, ids[who]).post(
        f"/admin/events/{event_id}/edit",
        data={
            "title": "Moved by the staff",
            "kind": "talk",
            "edition_id": _id(ids, destination),
            "published": "on",
        },
    )
    assert response.status_code == expected
    event = _event(app, event_id)
    assert event["edition_id"] == (ids[ends_in] if ends_in else None)
    if expected == 403:
        # Nothing of the form was applied on the way to the 403.
        assert event["title"] == f"Event of the {whose}"
    else:
        assert event["title"] == "Moved by the staff"
    if who == "contributor":
        # A contributor of A and C saves a draft in either of them.
        assert event["published"] is False


@pytest.mark.parametrize(
    "who, whose, named, expected, keeps",
    EDITED_AUTHORS,
    ids=[f"{a[0]} names {a[2] or 'nobody'}" for a in EDITED_AUTHORS],
)
def test_only_the_site_admin_changes_who_wrote_an_event(
    test_client, who, whose, named, expected, keeps
):
    app = test_client.application
    ids = _setup(app)
    event_id = ids[f"{whose}_event"]
    response = _as(test_client, ids[who]).post(
        f"/admin/events/{event_id}/edit",
        data={
            "title": "Edited by the staff",
            "kind": "talk",
            "edition_id": str(ids["A"]),
            "created_by": _id(ids, named),
        },
    )
    assert response.status_code == expected
    event = _event(app, event_id)
    assert event["created_by"] == (ids[keeps] if keeps else None)
    if expected == 403:
        assert event["title"] == f"Event of the {whose}"
    else:
        assert event["title"] == "Edited by the staff"


@pytest.mark.parametrize(
    "who, named, expected, keeps",
    NEW_AUTHORS,
    ids=[f"{a[0]} names {a[1] or 'nobody'}" for a in NEW_AUTHORS],
)
def test_a_new_event_is_written_by_whoever_adds_it(
    test_client, who, named, expected, keeps
):
    app = test_client.application
    ids = _setup(app)
    response = _as(test_client, ids[who]).post(
        "/admin/events/new",
        data={
            "title": "Added by the staff",
            "kind": "talk",
            "edition_id": str(ids["A"]),
            "created_by": _id(ids, named),
        },
    )
    assert response.status_code == expected
    with app.app_context():
        event = Event.query.filter_by(title="Added by the staff").first()
        if keeps is None:
            assert event is None
        else:
            assert event.created_by == ids[keeps]


# Values of the edition field that are not an edition id. All but "-1" used
# to reach int() in role_of and answer 500.
NOT_AN_ID = ["abc", "1.5", "-1", "1e3", "0x1", "\u00b2"]


@pytest.mark.parametrize("value", NOT_AN_ID)
@pytest.mark.parametrize("screen", ["new", "edit"])
def test_an_edition_that_is_not_an_id_is_refused(test_client, screen, value):
    app = test_client.application
    ids = _setup(app)
    event_id = ids["author_event"]
    url = "/admin/events/new" if screen == "new" else f"/admin/events/{event_id}/edit"
    response = _as(test_client, ids["author"]).post(
        url, data={"title": "Not an id", "kind": "talk", "edition_id": value}
    )
    assert response.status_code == 403
    with app.app_context():
        assert Event.query.filter_by(title="Not an id").first() is None
    assert _event(app, event_id)["edition_id"] == ids["A"]
