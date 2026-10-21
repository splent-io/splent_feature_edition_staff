"""The events form offers only the editions the account may add events to.

The editions feature draws the edition selector of the events form and sends
``event-edition-choices`` for it. This feature answers with the editions the
account may add events to, by the rule the enforcer applies to the saved
form, so the selector offers "No edition" to the site administrator only and
no destination that the save would answer with 403. Over HTTP, so the
screen's own gate, this feature's access policy and the enforcer all answer,
as they do for a visitor.
"""

from datetime import date
from html.parser import HTMLParser

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_events.models import Event

# Who opens the events form and the editions its selector offers, None
# standing for "No edition". The author holds their role in A and C, the
# contributor in A, the editor in A and B.
OFFERS = [
    ("author", ["A", "C"]),
    ("contributor", ["A"]),
    ("editor", ["A", "B"]),
    ("admin", [None, "A", "B", "C"]),
]


def _setup(app):
    """Editions A, B and C, an author of A and C, a contributor of A, an
    editor of A and B, the site administrator, and an event of edition A
    written by the author."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2085), ("B", 2086), ("C", 2087)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"selector-edition-{key.lower()}",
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
            ("contributor", "user", ("A",)),
            ("editor", "user", ("A", "B")),
            ("admin", "admin", ()),
        ):
            user = User(
                email=f"{key}-selector@test.local",
                password="secret123",
                active=True,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            for edition in editions:
                service.assign(user.id, ids[edition], key)
            ids[key] = user.id
        event = Event(
            title="Event of the author",
            slug="selector-event-of-the-author",
            kind="talk",
            edition_id=ids["A"],
            created_by=ids["author"],
        )
        db.session.add(event)
        db.session.commit()
        ids["event"] = event.id
        return ids


def _as(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    return client


class _Selector(HTMLParser):
    """The options of the edition selector, and the one selected."""

    def __init__(self):
        super().__init__()
        self.inside = False
        self.values = []
        self.selected = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "select" and attrs.get("name") == "edition_id":
            self.inside = True
        elif tag == "option" and self.inside:
            self.values.append(attrs.get("value"))
            if "selected" in attrs:
                self.selected = attrs.get("value")

    def handle_endtag(self, tag):
        if tag == "select":
            self.inside = False


def _selector(client, url):
    response = client.get(url)
    assert response.status_code == 200
    selector = _Selector()
    selector.feed(response.get_data(as_text=True))
    return selector


def _offers(selector, ids, keys):
    """Whether the selector offers exactly the editions *keys* name, once
    each, in the editions feature's order, with "No edition" first."""
    expected = {str(ids[key]) if key else "" for key in keys}
    values = selector.values
    first_is_none = bool(values) and values[0] == ""
    return (
        len(values) == len(expected)
        and set(values) == expected
        and first_is_none is (None in keys)
    )


@pytest.mark.parametrize("who, offered", OFFERS, ids=[o[0] for o in OFFERS])
def test_the_new_event_form_offers_the_editions_the_account_adds_events_to(
    test_client, who, offered
):
    ids = _setup(test_client.application)
    selector = _selector(_as(test_client, ids[who]), "/admin/events/new")
    assert _offers(selector, ids, offered), selector.values


def test_the_edit_form_offers_the_author_their_editions_with_the_event_in_its_own(
    test_client,
):
    ids = _setup(test_client.application)
    url = f"/admin/events/{ids['event']}/edit"
    selector = _selector(_as(test_client, ids["author"]), url)
    assert _offers(selector, ids, ["A", "C"]), selector.values
    assert selector.selected == str(ids["A"])


@pytest.mark.parametrize("who", ["author", "contributor", "editor"])
def test_every_edition_the_form_offers_is_one_the_save_accepts(test_client, who):
    app = test_client.application
    ids = _setup(app)
    client = _as(test_client, ids[who])
    offered = _selector(client, "/admin/events/new").values
    assert offered
    for value in offered:
        title = f"Added to {value or 'no edition'} by the {who}"
        response = client.post(
            "/admin/events/new",
            data={"title": title, "kind": "talk", "edition_id": value},
        )
        assert response.status_code == 302, value
        with app.app_context():
            assert Event.query.filter_by(title=title).one().edition_id == int(value)
