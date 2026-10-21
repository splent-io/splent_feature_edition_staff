"""Each row of the events list offers the buttons its screens open for that
event.

The events list asks has_role, with the endpoint a button opens and the
event of its row, before drawing Move, Edit and delete, and this feature's
access policy answers for that event with the check the enforcer runs on
that screen. So the editor of an edition gets the buttons on the rows of its
events, an author on the rows of the events they wrote, with delete, a
contributor on those rows without delete, and nobody on the events of
another edition, while the site administrator gets them on every row. Over
HTTP, so the screens' own gate, this feature's access policy and the
enforcer all answer, as they do for a visitor.
"""

from datetime import date
from html.parser import HTMLParser

import pytest
from flask_login import login_user

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.enforcer import staff_of_some_edition
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_events.models import Event

# The events of _setup: "own" is an event of edition A the author and the
# contributor wrote, "other" one of edition A the editor wrote, "in_b" one
# of edition B.
EVENTS = ("own", "other", "in_b")

# Who opens the list, and on which rows they get Edit and Move, and delete.
ROLES = [
    ("editor", {"own", "other"}, {"own", "other"}),
    ("author", {"own"}, {"own"}),
    ("contributor", {"own"}, set()),
    ("admin", set(EVENTS), set(EVENTS)),
]


class _Buttons(HTMLParser):
    """Where the page's links and forms lead."""

    def __init__(self):
        super().__init__()
        self.links = set()
        self.forms = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and attrs.get("href"):
            self.links.add(attrs["href"])
        elif tag == "form" and attrs.get("action"):
            self.forms.add(attrs["action"])


def _setup(app, author="author"):
    """Editions A and B, an account of each role in A, whose account role is
    "user", the site administrator, and the events of EVENTS. *author* is
    the account that wrote "own"."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2076), ("B", 2077)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"event-rows-edition-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                published=True,
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        for key, _, _ in ROLES:
            user = User(
                email=f"{key}-event-rows@test.local",
                password="secret123",
                active=True,
                role="admin" if key == "admin" else "user",
            )
            db.session.add(user)
            db.session.commit()
            ids[key] = user.id
            if key != "admin":
                EditionStaffService().assign(user.id, ids["A"], key)
        for key, edition, writer in (
            ("own", "A", author),
            ("other", "A", "editor"),
            ("in_b", "B", "admin"),
        ):
            event = Event(
                title=f"Event {key}",
                slug=f"event-rows-{key}",
                edition_id=ids[edition],
                created_by=ids[writer],
                published=False,
            )
            db.session.add(event)
            db.session.commit()
            ids[key] = event.id
        return ids


def _row(ids, key):
    """Where the Edit and Move buttons of the row of event *key* lead, and
    where its delete button does."""
    event_id = ids[key]
    return (
        {f"/admin/events/{event_id}/edit"},
        {f"/admin/events/{event_id}/move"},
        {f"/admin/events/{event_id}/delete"},
    )


def _list(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    response = client.get("/admin/events")
    assert response.status_code == 200
    buttons = _Buttons()
    buttons.feed(response.get_data(as_text=True))
    return buttons


def _author_of_own(who):
    # The editor wrote "other", so "own" is written by the account itself
    # for the author and the contributor, and by the author otherwise.
    return who if who in ("author", "contributor") else "author"


@pytest.mark.parametrize(
    "who, editable, deletable", ROLES, ids=[who for who, _, _ in ROLES]
)
def test_each_row_offers_what_its_event_allows(test_client, who, editable, deletable):
    ids = _setup(test_client.application, author=_author_of_own(who))
    buttons = _list(test_client, ids[who])
    for key in EVENTS:
        edit, move, delete = _row(ids, key)
        if key in editable:
            assert edit <= buttons.links, key
            assert move <= buttons.forms, key
        else:
            assert not edit & buttons.links, key
            assert not move & buttons.forms, key
        if key in deletable:
            assert delete <= buttons.forms, key
        else:
            assert not delete & buttons.forms, key


@pytest.mark.parametrize("who", [who for who, _, _ in ROLES])
def test_every_row_button_opens(test_client, who):
    """What a row draws, the account can open: no button answers 403."""
    ids = _setup(test_client.application, author=_author_of_own(who))
    buttons = _list(test_client, ids[who])
    for key in EVENTS:
        edit, move, delete = _row(ids, key)
        for url in sorted(edit & buttons.links):
            assert test_client.get(url).status_code == 200, url
        for url in sorted(move & buttons.forms):
            response = test_client.post(url, data={"group": "workshop"})
            assert response.status_code == 302, url
    for key in EVENTS:
        for url in sorted(_row(ids, key)[2] & buttons.forms):
            assert test_client.post(url).status_code == 302, url


# =====================================================================
# The policy, asked about one event
# =====================================================================
# Who of the accounts of _setup opens each screen for the events "own",
# "other" and "in_b", the author having written "own". The site
# administrator passes, and the roles decide.
ONE_EVENT = {
    "events.admin_edit": {
        "editor": (True, True, False),
        "author": (True, False, False),
        "contributor": (False, False, False),
        "admin": (None, None, None),
    },
    "events.admin_move": {
        "editor": (True, True, False),
        "author": (True, False, False),
        "contributor": (False, False, False),
        "admin": (None, None, None),
    },
    "events.admin_delete": {
        "editor": (True, True, False),
        "author": (True, False, False),
        "contributor": (False, False, False),
        "admin": (None, None, None),
    },
}


@pytest.mark.parametrize("endpoint", sorted(ONE_EVENT))
def test_the_policy_answers_for_the_event_it_is_asked_about(test_client, endpoint):
    """Asked with view_args that name an event, as a button on the row of
    that event asks, the policy answers as the enforcer's check of that
    screen does for it."""
    ids = _setup(test_client.application)
    with test_client.application.test_request_context("/admin/events"):
        for who, expected in ONE_EVENT[endpoint].items():
            user = db.session.get(User, ids[who])
            for key, answer in zip(EVENTS, expected):
                view_args = {"event_id": ids[key]}
                got = staff_of_some_edition(user, endpoint, view_args)
                assert got is answer, (who, key)


def test_the_edit_check_reads_the_form_of_its_own_save_only(test_client):
    """A form that names another author is refused on the save of that
    event, and does not change what the policy answers about another event
    while that save is served."""
    app = test_client.application
    ids = _setup(app)
    foreign = {"title": "Renamed", "created_by": str(ids["admin"])}
    with app.test_request_context(
        f"/admin/events/{ids['own']}/edit", method="POST", data=foreign
    ):
        user = db.session.get(User, ids["editor"])
        login_user(user)
        own = {"event_id": ids["own"]}
        other = {"event_id": ids["other"]}
        assert staff_of_some_edition(user, "events.admin_edit", own) is False
        assert staff_of_some_edition(user, "events.admin_edit", other) is True
