"""Unit tests for the capability matrix (pure logic, no DB)."""

from types import SimpleNamespace

from splent_io.splent_feature_edition_staff.services import EditionStaffService


def _svc(role_map=None, admin=False):
    """A service whose role_of/is_admin are stubbed, so can() is tested alone."""
    svc = EditionStaffService.__new__(EditionStaffService)
    role_map = role_map or {}
    svc.role_of = (
        lambda user, edition_id: role_map.get(int(edition_id)) if edition_id else None
    )
    svc.is_admin = staticmethod(lambda user: admin)
    return svc


def _user(uid=1):
    return SimpleNamespace(id=uid, is_authenticated=True, role="user")


def _event(owner=1, edition=10):
    return SimpleNamespace(created_by=owner, edition_id=edition)


def test_admin_can_do_everything():
    svc = _svc(admin=True)
    for action in (
        "create_event",
        "edit_event",
        "publish_event",
        "delete_event",
        "manage_edition",
        "manage_staff",
    ):
        assert svc.can(_user(), action, 10, obj=_event(owner=999)) is True


def test_editor_manages_all_of_its_edition_only():
    svc = _svc({10: "editor"})
    u = _user()
    assert svc.can(u, "edit_event", 10, obj=_event(owner=999)) is True
    assert svc.can(u, "publish_event", 10, obj=_event(owner=999)) is True
    assert svc.can(u, "manage_edition", 10) is True
    # nothing on another edition
    assert svc.can(u, "edit_event", 20, obj=_event(owner=1, edition=20)) is False


def test_author_only_owns_and_cannot_manage_edition():
    svc = _svc({10: "author"})
    u = _user(1)
    assert svc.can(u, "create_event", 10) is True
    assert svc.can(u, "edit_event", 10, obj=_event(owner=1)) is True
    assert svc.can(u, "publish_event", 10, obj=_event(owner=1)) is True
    assert svc.can(u, "edit_event", 10, obj=_event(owner=2)) is False
    assert svc.can(u, "manage_edition", 10) is False


def test_contributor_writes_own_drafts_only():
    svc = _svc({10: "contributor"})
    u = _user(1)
    assert svc.can(u, "create_event", 10) is True
    assert svc.can(u, "edit_event", 10, obj=_event(owner=1)) is True
    assert svc.can(u, "publish_event", 10, obj=_event(owner=1)) is False
    assert svc.can(u, "delete_event", 10, obj=_event(owner=1)) is False
    assert svc.forces_draft(u, 10) is True


def test_stranger_can_do_nothing():
    svc = _svc({})
    assert svc.can(_user(), "create_event", 10) is False
    assert svc.can(_user(), "view_admin", 10) is False


def test_only_a_signed_in_account_with_the_active_flag_is_active():
    active = EditionStaffService.is_active_account
    assert active(SimpleNamespace(is_authenticated=True, active=True)) is True
    assert active(SimpleNamespace(is_authenticated=True, active=False)) is False
    # Read as has_role reads it: no flag at all counts as inactive.
    assert active(SimpleNamespace(is_authenticated=True)) is False
    assert active(SimpleNamespace(is_authenticated=False, active=True)) is False
    assert active(None) is False
