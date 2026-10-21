"""The button that takes a person off an edition asks first, intact.

The question goes into the inline script of the button's form as JSON, so
a quote in its translation stays part of the text the browser shows and
cannot end the string and run the rest as code.
"""

import json
import re
from datetime import date
from html.parser import HTMLParser

from flask_babel import gettext

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions.models import Edition


class _Confirmations(HTMLParser):
    """The onsubmit script of each form, by where the form leads, as the
    browser reads it once the attribute is unescaped."""

    def __init__(self):
        super().__init__()
        self.scripts = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("onsubmit"):
            self.scripts[attrs.get("action")] = attrs["onsubmit"]


def test_the_question_reaches_confirm_as_one_string(test_client):
    app = test_client.application
    with app.app_context():
        edition = Edition(
            name="Edition A",
            slug="revoke-confirmation-a",
            starts_on=date(2073, 11, 1),
            ends_on=date(2073, 11, 3),
            published=True,
        )
        db.session.add(edition)
        db.session.commit()
        ids = {"A": edition.id}
        for key, role in (("author", "user"), ("admin", "admin")):
            user = User(
                email=f"{key}-revoke@test.local",
                password="secret123",
                active=True,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            ids[key] = user.id
        EditionStaffService().assign(ids["author"], ids["A"], "author")
    with test_client.session_transaction() as session:
        session["_user_id"] = str(ids["admin"])
        session["_fresh"] = True
    response = test_client.get(f"/admin/editions/{ids['A']}/staff")
    assert response.status_code == 200
    page = _Confirmations()
    page.feed(response.get_data(as_text=True))
    script = page.scripts[f"/admin/editions/{ids['A']}/staff/{ids['author']}/revoke"]
    match = re.fullmatch(r"return confirm\((.*)\)", script)
    assert match, script
    with app.test_request_context():
        question = gettext("Remove this person from the edition?")
    assert json.loads(match.group(1)) == question
