"""The editor of an edition does not change the current edition another way.

The site shows the flagged edition as current while it is published, and
with none flagged, the published edition that starts last (by number when
two start the same day). So unpublishing the flagged edition, publishing a
draft or moving a start date can change which edition the site shows as
current without touching the flag. The enforcer refuses the editor of an
edition the unpublishing of the flagged edition, and any save that changes
whether the edition is published, its start date or its number when it
would change the current edition, and sends the save back to the form with
the reason. The site administrator does any of it.
Over HTTP, so the screen's own gate, this feature's access policy and the
enforcer all answer, as they do for a visitor.
"""

from datetime import date
from urllib.parse import urlsplit

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_editions.services import EditionsService

# Edition A as stored, edition B beside it (published, starting on 1 November
# 2089, unless it says otherwise, and stored after A), what the form changes
# in A, what becomes of the editor's save (see _outcome), and whether the
# change moves the current edition when the site administrator saves it.
SAVES = [
    (
        "unpublishing the flagged edition",
        dict(year=2088, is_current=True),
        {},
        {"published": False},
        "refused",
        True,
    ),
    (
        # The flag is the editor's to keep published also when another
        # edition carries it too, as data written outside the form can leave
        # it, and then unpublishing it moves nothing.
        "unpublishing a flagged edition under a second flag",
        dict(year=2088, is_current=True),
        dict(is_current=True),
        {"published": False},
        "refused",
        False,
    ),
    (
        # Saving a flagged edition clears every other flag, so with two
        # flagged a rename of the one stored first, which current() does
        # not return, makes it the current edition.
        "renaming a flagged edition under a second flag",
        dict(year=2088, is_current=True),
        dict(is_current=True),
        {"name": "Edition A renamed"},
        "refused",
        True,
    ),
    (
        "unpublishing under another flag",
        dict(year=2090),
        dict(is_current=True),
        {"published": False},
        "saved",
        False,
    ),
    (
        "moving the flagged edition",
        dict(year=2088, is_current=True),
        {},
        {"starts_on": date(2001, 1, 1)},
        "saved",
        False,
    ),
    (
        "unpublishing the one that starts last",
        dict(year=2090),
        {},
        {"published": False},
        "refused",
        True,
    ),
    (
        "unpublishing one that starts earlier",
        dict(year=2088),
        {},
        {"published": False},
        "saved",
        False,
    ),
    (
        "moving past the one that starts last",
        dict(year=2088),
        {},
        {"starts_on": date(2095, 1, 1)},
        "refused",
        True,
    ),
    (
        "moving behind the one that starts last",
        dict(year=2090),
        {},
        {"starts_on": date(2001, 1, 1)},
        "refused",
        True,
    ),
    (
        "moving and staying earlier",
        dict(year=2088),
        {},
        {"starts_on": date(2001, 1, 1)},
        "saved",
        False,
    ),
    (
        "publishing a draft that would start last",
        dict(year=2090, published=False),
        {},
        {"published": True},
        "refused",
        True,
    ),
    (
        "publishing a draft that starts earlier",
        dict(year=2088, published=False),
        {},
        {"published": True},
        "saved",
        False,
    ),
    (
        "publishing the flagged draft",
        dict(year=2088, published=False, is_current=True),
        {},
        {"published": True},
        "refused",
        True,
    ),
    (
        "renumbering past a tie of start dates",
        dict(year=2089, number=1),
        dict(number=2),
        {"number": 3},
        "refused",
        True,
    ),
    (
        "renumbering within a tie of start dates",
        dict(year=2089, number=1),
        dict(number=4),
        {"number": 3},
        "saved",
        False,
    ),
]


def _setup(app, a, b):
    """Editions A and B as asked, the editor of A, whose account role is
    "user", and the site administrator."""
    with app.app_context():
        ids = {}
        for key, values in (("A", a), ("B", {"year": 2089, **b})):
            values = dict(values)
            year = values.pop("year")
            edition = Edition(
                name=f"Edition {key}",
                slug=f"moving-current-{key.lower()}",
                starts_on=date(year, 11, 1),
                ends_on=date(year, 11, 3),
                **{"published": True, "is_current": False, **values},
            )
            db.session.add(edition)
            db.session.commit()
            ids[key] = edition.id
        for key, role in (("editor", "user"), ("admin", "admin")):
            user = User(
                email=f"{key}-moving@test.local",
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


def _state(app, ids):
    """Edition A as stored, and which edition is current, by key."""
    with app.app_context():
        db.session.remove()
        edition = db.session.get(Edition, ids["A"])
        current = EditionsService().current()
        names = {ids["A"]: "A", ids["B"]: "B"}
        return {
            "name": edition.name,
            "published": edition.published,
            "starts_on": edition.starts_on,
            "number": edition.number,
            "is_current": edition.is_current,
            "current": names.get(current.id) if current else None,
        }


def _form(state, change):
    """What the edit form sends for edition A as stored, with *change*."""
    values = {**state, **change}
    form = {"name": values["name"], "ends_on": ""}
    if values["starts_on"]:
        form["starts_on"] = values["starts_on"].isoformat()
    if values["number"] is not None:
        form["number"] = str(values["number"])
    if values["published"]:
        form["published"] = "on"
    if values["is_current"]:
        form["is_current"] = "on"
    return form


CASES = [pytest.param(*save[1:], id=save[0]) for save in SAVES]


@pytest.mark.parametrize("a, b, change, expected, moves", CASES)
def test_the_editor_leaves_the_current_edition_where_it_is(
    test_client, a, b, change, expected, moves
):
    app = test_client.application
    ids = _setup(app, a, b)
    before = _state(app, ids)
    url = f"/admin/editions/{ids['A']}/edit"
    response = _as(test_client, ids["editor"]).post(url, data=_form(before, change))
    assert _outcome(test_client, response, url) == expected
    after = _state(app, ids)
    assert after["current"] == before["current"]
    if expected == "refused":
        # Nothing of the form was applied on the way back to the form.
        assert after == before
    else:
        assert after == {**before, **change}


@pytest.mark.parametrize("a, b, change, expected, moves", CASES)
def test_the_site_admin_changes_the_current_edition_any_way(
    test_client, a, b, change, expected, moves
):
    app = test_client.application
    ids = _setup(app, a, b)
    before = _state(app, ids)
    url = f"/admin/editions/{ids['A']}/edit"
    response = _as(test_client, ids["admin"]).post(url, data=_form(before, change))
    assert _outcome(test_client, response, url) == "saved"
    after = _state(app, ids)
    assert {k: after[k] for k in change} == change
    assert (after["current"] != before["current"]) is moves


@pytest.mark.parametrize("a_was_current", [True, False])
def test_a_stale_form_is_refused(test_client, a_was_current):
    """The form carries the flag as it was when it was drawn. When the site
    administrator moves the flag in between, the editor's save no longer
    matches it and is refused, so it cannot put the flag back."""
    app = test_client.application
    ids = _setup(
        app,
        dict(year=2088, is_current=a_was_current),
        dict(is_current=not a_was_current),
    )
    form = _form(_state(app, ids), {})
    current = "B" if a_was_current else "A"
    response = _as(test_client, ids["admin"]).post(
        f"/admin/editions/{ids[current]}/current"
    )
    assert response.status_code == 302
    before = _state(app, ids)
    url = f"/admin/editions/{ids['A']}/edit"
    response = _as(test_client, ids["editor"]).post(url, data=form)
    assert _outcome(test_client, response, url) == "refused"
    assert _state(app, ids) == before
    assert before["current"] == current


def test_the_form_says_when_the_dates_decide_the_current_edition(test_client):
    """With no edition flagged, a line under the start date tells the editor
    that the dates decide which edition is current. The site administrator
    is not told."""
    app = test_client.application
    ids = _setup(app, dict(year=2088), {})
    url = f"/admin/editions/{ids['A']}/edit"
    editor = _as(test_client, ids["editor"]).get(url).get_data(as_text=True)
    assert 'id="dates-decide-current"' in editor
    admin = _as(test_client, ids["admin"]).get(url).get_data(as_text=True)
    assert 'id="dates-decide-current"' not in admin
