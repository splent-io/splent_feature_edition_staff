"""Only the site administrator says which edition is current.

The edit form of an edition sends its current edition flag, and the editions
admin saves it, clearing the flag of every other edition. The editor of an
edition opens that form, so the enforcer refuses a save whose flag differs
from the edition's own to all but the site administrator, sending it back
to the form with the reason, and the form shows anyone else the flag
without letting them change it. The flagged edition is
the current one while it is published, so the form shows them its Published
box locked too, and says why. Over HTTP, so the screen's own gate, this
feature's access policy and the enforcer all answer, as they do for a
visitor. test_moving_the_current_edition.py covers the other ways a save
could change the current edition.
"""

from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlsplit

import pytest
from markupsafe import escape

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition

# Who saves edition A, whether A is current before the save, whether the
# form sends the flag, what becomes of the save (see _outcome) and whether A
# is current after.
SAVES = [
    ("editor", False, False, "saved", False),
    ("editor", True, True, "saved", True),
    ("editor", False, True, "refused", False),
    ("editor", True, False, "refused", True),
    ("staff", False, True, "refused", False),
    ("staff", True, False, "refused", True),
    ("admin", False, True, "saved", True),
    ("admin", True, False, "saved", False),
]


def _setup(app, a_is_current):
    """Editions A and B, the one flagged current as asked, an editor of A
    whose account role is "user", an editor of A whose account role is
    "staff", and the site administrator."""
    with app.app_context():
        ids = {}
        for key, year in (("A", 2088), ("B", 2089)):
            edition = Edition(
                name=f"Edition {key}",
                slug=f"current-edition-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                is_current=(key == "A") is a_is_current,
                published=True,
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        for key, role in (("editor", "user"), ("staff", "staff"), ("admin", "admin")):
            user = User(
                email=f"{key}-current@test.local",
                password="secret123",
                active=True,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            ids[key] = user.id
            if key != "admin":
                EditionStaffService().assign(user.id, ids["A"], "editor")
        return ids


def _save_id(who, was_current, sends, expected, is_current):
    if was_current == sends:
        return f"{who} keeps the flag"
    return f"{who} {'unflags' if was_current else 'flags'} the edition"


def _as(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
    return client


def _outcome(client, response, form_url):
    """ "saved" for a save that went on to the editions list, "refused" for
    one sent back to the form with the reason flashed, else the status."""
    if response.status_code != 302:
        return response.status_code
    if urlsplit(response.headers["Location"]).path != form_url:
        return "saved"
    with client.session_transaction() as session:
        flashed = session.get("_flashes", [])
    return "refused" if flashed and flashed[-1][0] == "danger" else "sent back"


def _edition(app, edition_id):
    with app.app_context():
        edition = db.session.get(Edition, edition_id)
        return {
            "name": edition.name,
            "is_current": edition.is_current,
            "published": edition.published,
        }


class _EditionForm(HTMLParser):
    """What a browser sends for the edit form of an edition, the current
    edition and Published boxes as they are drawn, and the ids of the
    elements in the form."""

    def __init__(self):
        super().__init__()
        self.inside = False
        self.fields = {}
        self.checkbox = None
        self.published = None
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and "card" in (attrs.get("class") or "").split():
            self.inside = True
        if self.inside and attrs.get("id"):
            self.ids.add(attrs["id"])
        if not self.inside or tag != "input":
            return
        if attrs.get("id") == "is_current":
            self.checkbox = attrs
        if attrs.get("id") == "published":
            self.published = attrs
        name = attrs.get("name")
        if not name or "disabled" in attrs:
            return
        if attrs.get("type") == "checkbox" and "checked" not in attrs:
            return
        self.fields[name] = attrs.get("value") or "on"

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


def _form(client, edition_id):
    response = client.get(f"/admin/editions/{edition_id}/edit")
    assert response.status_code == 200
    form = _EditionForm()
    form.feed(response.get_data(as_text=True))
    assert form.checkbox is not None, "the form draws no current edition flag"
    return form


@pytest.mark.parametrize(
    "who, was_current, sends, expected, is_current",
    SAVES,
    ids=[_save_id(*save) for save in SAVES],
)
def test_only_the_site_admin_changes_the_current_edition(
    test_client, who, was_current, sends, expected, is_current
):
    app = test_client.application
    ids = _setup(app, was_current)
    # The edition stays published, so only the flag decides the save.
    form = {"name": "Renamed by its staff", "published": "on"}
    if sends:
        form["is_current"] = "on"
    url = f"/admin/editions/{ids['A']}/edit"
    response = _as(test_client, ids[who]).post(url, data=form)
    assert _outcome(test_client, response, url) == expected
    edition = _edition(app, ids["A"])
    assert edition["is_current"] is is_current
    if expected == "refused":
        # Nothing of the form was applied on the way back to the form.
        assert edition["name"] == "Edition A"
        assert _edition(app, ids["B"])["is_current"] is not was_current
    else:
        assert edition["name"] == "Renamed by its staff"


@pytest.mark.parametrize("who", ["editor", "staff"])
@pytest.mark.parametrize("a_is_current", [True, False])
def test_the_staff_of_an_edition_see_the_flag_but_cannot_change_it(
    test_client, who, a_is_current
):
    ids = _setup(test_client.application, a_is_current)
    form = _form(_as(test_client, ids[who]), ids["A"])
    assert "disabled" in form.checkbox
    assert ("checked" in form.checkbox) is a_is_current


@pytest.mark.parametrize("a_is_current", [True, False])
def test_the_site_admin_changes_the_flag(test_client, a_is_current):
    ids = _setup(test_client.application, a_is_current)
    form = _form(_as(test_client, ids["admin"]), ids["A"])
    assert "disabled" not in form.checkbox
    assert form.checkbox.get("name") == "is_current"


@pytest.mark.parametrize("who", ["editor", "staff"])
def test_the_staff_see_the_published_box_of_the_current_edition_locked(
    test_client, who
):
    ids = _setup(test_client.application, True)
    form = _form(_as(test_client, ids[who]), ids["A"])
    assert "disabled" in form.published
    assert "checked" in form.published
    # A hidden field sends it as it is, and a line says why it is locked.
    assert form.fields.get("published") == "on"
    assert "published-locked" in form.ids


@pytest.mark.parametrize("who", ["editor", "staff"])
def test_the_staff_get_the_published_box_of_another_edition_open(test_client, who):
    ids = _setup(test_client.application, False)
    form = _form(_as(test_client, ids[who]), ids["A"])
    assert "disabled" not in form.published
    assert form.published.get("name") == "published"
    assert "published-locked" not in form.ids


@pytest.mark.parametrize("a_is_current", [True, False])
def test_the_site_admin_gets_the_published_box_open(test_client, a_is_current):
    ids = _setup(test_client.application, a_is_current)
    form = _form(_as(test_client, ids["admin"]), ids["A"])
    assert "disabled" not in form.published
    assert form.published.get("name") == "published"
    assert "published-locked" not in form.ids


@pytest.mark.parametrize("a_is_current", [True, False])
def test_the_editor_saves_the_form_as_drawn(test_client, a_is_current):
    """The flag is shown but not sent, and the hidden field keeps it. So is
    the Published box of the current edition."""
    app = test_client.application
    ids = _setup(app, a_is_current)
    client = _as(test_client, ids["editor"])
    fields = _form(client, ids["A"]).fields
    fields["name"] = "Renamed by its editor"
    response = client.post(f"/admin/editions/{ids['A']}/edit", data=fields)
    assert response.status_code == 302
    assert _edition(app, ids["A"]) == {
        "name": "Renamed by its editor",
        "is_current": a_is_current,
        "published": True,
    }


@pytest.mark.parametrize("a_is_current", [True, False])
def test_a_refused_save_says_why_on_the_form(test_client, a_is_current):
    """The editor opens the form, so a save refused by the current edition
    rules lands back on it, with the reason above the form and the flag as
    it is stored."""
    app = test_client.application
    ids = _setup(app, a_is_current)
    client = _as(test_client, ids["editor"])
    url = f"/admin/editions/{ids['A']}/edit"
    form = {"name": "Renamed by its editor", "published": "on"}
    if not a_is_current:
        form["is_current"] = "on"
    response = client.post(url, data=form)
    assert _outcome(client, response, url) == "refused"
    with client.session_transaction() as session:
        reason = session["_flashes"][-1][1]
    page = client.get(url).get_data(as_text=True)
    assert 'class="alert alert-danger' in page
    assert str(escape(reason)) in page
    drawn = _EditionForm()
    drawn.feed(page)
    assert ("checked" in drawn.checkbox) is a_is_current
