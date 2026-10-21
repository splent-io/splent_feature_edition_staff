"""With a version of editions too old for the current edition check, a save
of an edition by its staff is refused.

The enforcer reads the edition form with editions' edition_form_data and
asks EditionsService.current_if_saved what the current edition would be
after the save, which splent_feature_editions has since 0.2.0. Against an
older version, which has neither, it cannot tell whether the save moves the
current edition, so it logs why and answers 403, and nothing is saved. Over
HTTP, with the missing piece taken out of the installed editions.
"""

from datetime import date

import pytest

from splent_framework.db import db
from splent_io.splent_feature_auth.models import User
from splent_io.splent_feature_edition_staff.services import EditionStaffService
from splent_io.splent_feature_editions import routes as editions_routes
from splent_io.splent_feature_editions.models import Edition
from splent_io.splent_feature_editions.services import EditionsService


def _setup(app):
    """Edition A, the current one, and its editor, whose account role is
    "user"."""
    with app.app_context():
        edition = Edition(
            name="Edition A",
            slug="older-editions-a",
            starts_on=date(2086, 11, 1),
            ends_on=date(2086, 11, 3),
            is_current=True,
            published=True,
        )
        db.session.add(edition)
        db.session.commit()
        user = User(
            email="editor-older@test.local",
            password="secret123",
            active=True,
            role="user",
        )
        db.session.add(user)
        db.session.commit()
        EditionStaffService().assign(user.id, edition.id, "editor")
        return edition.id, user.id


@pytest.mark.parametrize(
    "missing",
    [
        (editions_routes, "edition_form_data"),
        (EditionsService, "current_if_saved"),
    ],
    ids=["edition_form_data", "current_if_saved"],
)
def test_the_save_is_refused_and_the_reason_logged(test_client, monkeypatch, missing):
    app = test_client.application
    edition_id, editor_id = _setup(app)
    monkeypatch.delattr(*missing)
    logged = []
    monkeypatch.setattr(app.logger, "error", lambda message, *a: logged.append(message))
    with test_client.session_transaction() as session:
        session["_user_id"] = str(editor_id)
        session["_fresh"] = True
    # The form as drawn, with a new name: a save that moves nothing.
    response = test_client.post(
        f"/admin/editions/{edition_id}/edit",
        data={"name": "Renamed", "published": "on", "is_current": "on"},
    )
    assert response.status_code == 403
    assert any("splent_feature_editions 0.2.0" in message for message in logged)
    with app.app_context():
        db.session.remove()
        assert db.session.get(Edition, edition_id).name == "Edition A"
