"""The staff of an edition are not offered the site-level buttons.

Adding, deleting and flagging an edition as current belong to the site
administrator, so the enforcer answers them with 403 for anyone else, and
this feature's access policy refuses those screens to the same accounts. The
editions feature draws "+ Add edition", "Set current" and the delete button
of its list, and "+ New edition" in the events admin header, only when the
screen they open lets the account in, so the editor of an edition does not
see them and the site administrator does. Over HTTP, so the screens' own
gate, this feature's access policy and the enforcer all answer, as they do
for a visitor.
"""

from datetime import date
from html.parser import HTMLParser

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition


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
    """Edition A, flagged as current, edition B, the editor of both, whose
    account role is "user", and the site administrator."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2076), ("B", 2077)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"site-level-edition-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                is_current=key == "A",
                published=True,
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        for key, role in (("editor", "user"), ("admin", "admin")):
            user = User(
                email=f"{key}-site-level@test.local",
                password="secret123",
                active=True,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            ids[key] = user.id
        for key in ("A", "B"):
            EditionStaffService().assign(ids["editor"], ids[key], "editor")
        return ids


def _buttons(client, user_id, url):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    response = client.get(url)
    assert response.status_code == 200
    buttons = _Buttons()
    buttons.feed(response.get_data(as_text=True))
    return buttons


def _site_level(ids):
    """The site-level buttons of the editions list, as where they lead."""
    links = {"/admin/editions/new"}
    forms = {f"/admin/editions/{ids['B']}/current"}
    forms |= {f"/admin/editions/{ids[key]}/delete" for key in ("A", "B")}
    return links, forms


@pytest.mark.parametrize("who, shown", [("editor", False), ("admin", True)])
def test_the_editions_list_offers_the_site_level_buttons_to_the_admin(
    test_client, who, shown
):
    ids = _setup(test_client.application)
    buttons = _buttons(test_client, ids[who], "/admin/editions")
    links, forms = _site_level(ids)
    assert (links <= buttons.links) is shown
    assert (forms <= buttons.forms) is shown
    if not shown:
        assert not links & buttons.links
        assert not forms & buttons.forms
        # The screens the editor does open keep their buttons.
        for key in ("A", "B"):
            assert f"/admin/editions/{ids[key]}/edit" in buttons.links


@pytest.mark.parametrize("who, shown", [("editor", False), ("admin", True)])
def test_the_events_header_offers_a_new_edition_to_the_admin(test_client, who, shown):
    ids = _setup(test_client.application)
    buttons = _buttons(test_client, ids[who], "/admin/events")
    assert "/admin/editions" in buttons.links
    assert ("/admin/editions/new" in buttons.links) is shown


@pytest.mark.parametrize("who", ["editor", "admin"])
def test_every_button_on_the_editions_list_opens(test_client, who):
    """What the list draws, the account can open: no button answers 403."""
    ids = _setup(test_client.application)
    client = test_client
    buttons = _buttons(client, ids[who], "/admin/editions")
    for url in sorted(u for u in buttons.links if u.startswith("/admin/editions")):
        assert client.get(url).status_code == 200, url
