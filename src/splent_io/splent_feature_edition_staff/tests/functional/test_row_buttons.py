"""Each row of the editions list offers the buttons its screens open for
that edition.

The editions list asks has_role, with the endpoint a button opens and the
edition of its row, before drawing Edit, Photos, Posters, Sponsors and Adopt
events, and this feature's access policy answers for that edition as the
enforcer will. So the editor of an edition gets those buttons on its row
and on no other, an author or a contributor, who manage no edition, gets
none, and the site administrator gets them on every row. Over HTTP, so the
screens' own gate, this feature's access policy and the enforcer all
answer, as they do for a visitor.
"""

from datetime import date
from html.parser import HTMLParser

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition

# Who opens the list, and the editions whose rows carry their buttons.
ROLES = [
    ("editor", {"A"}),
    ("author", set()),
    ("contributor", set()),
    ("admin", {"A", "B"}),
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


def _setup(app):
    """Editions A and B, an account of each role in A, whose account role
    is "user", and the site administrator."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2074), ("B", 2075)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"row-buttons-edition-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                published=True,
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        for key, _ in ROLES:
            user = User(
                email=f"{key}-row-buttons@test.local",
                password="secret123",
                active=True,
                role="admin" if key == "admin" else "user",
            )
            db.session.add(user)
            db.session.commit()
            ids[key] = user.id
            if key != "admin":
                EditionStaffService().assign(user.id, ids["A"], key)
        return ids


def _row(ids, key):
    """Where the buttons of the row of edition *key* lead, but the
    site-level ones, which test_site_level_buttons.py covers."""
    edition_id = ids[key]
    links = {
        f"/admin/editions/{edition_id}/edit",
        f"/admin/editions/{edition_id}/photos",
        f"/admin/editions/{edition_id}/photos?kind=poster",
        f"/admin/editions/{edition_id}/sponsors",
    }
    forms = {f"/admin/editions/{edition_id}/adopt"}
    return links, forms


def _list(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    response = client.get("/admin/editions")
    assert response.status_code == 200
    buttons = _Buttons()
    buttons.feed(response.get_data(as_text=True))
    return buttons


@pytest.mark.parametrize("who, rows", ROLES, ids=[who for who, _ in ROLES])
def test_each_row_offers_what_its_edition_allows(test_client, who, rows):
    ids = _setup(test_client.application)
    buttons = _list(test_client, ids[who])
    for key in ("A", "B"):
        links, forms = _row(ids, key)
        if key in rows:
            assert links <= buttons.links, key
            assert forms <= buttons.forms, key
        else:
            assert not links & buttons.links, key
            assert not forms & buttons.forms, key


@pytest.mark.parametrize("who", [who for who, _ in ROLES])
def test_every_row_button_opens(test_client, who):
    """What a row draws, the account can open: no button answers 403."""
    ids = _setup(test_client.application)
    buttons = _list(test_client, ids[who])
    rows = set().union(*(_row(ids, key)[0] for key in ("A", "B")))
    for url in sorted(rows & buttons.links):
        assert test_client.get(url).status_code == 200, url
    adopt = set().union(*(_row(ids, key)[1] for key in ("A", "B")))
    for url in sorted(adopt & buttons.forms):
        assert test_client.post(url).status_code == 302, url
