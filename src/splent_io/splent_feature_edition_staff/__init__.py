from splent_framework.blueprints.base_blueprint import create_blueprint
from splent_framework.refinement import refine_model
from splent_framework.services.service_locator import register_service

from splent_io.splent_feature_edition_staff.models import EventOwnerMixin
from splent_io.splent_feature_edition_staff.services import EditionStaffService

edition_staff_bp = create_blueprint(__name__)


def init_feature(app):
    from splent_framework.decorators.decorators import register_access_policy
    from splent_io.splent_feature_edition_staff.enforcer import (
        ADMIN_PREFIXES,
        install,
        staff_of_some_edition,
    )
    from splent_io.splent_feature_edition_staff.signals import register_event_hooks

    # Events gain an author (Event.created_by). Applied here as well as through
    # the declared refinement so the feature is correct when loaded on its own.
    refine_model("Event", EventOwnerMixin)
    register_service(app, "EditionStaffService", EditionStaffService)
    register_event_hooks()
    # The enforcer narrows the events and editions admin per edition, before
    # the view runs. Those screens also ask for a panel role, which the staff
    # of an edition do not have (their account role is plain "user"), so the
    # policy lets them past that gate on the screens the enforcer decides for
    # them. See enforcer.py for how the two fit.
    install(app)
    for prefix in ADMIN_PREFIXES:
        register_access_policy(prefix, staff_of_some_edition)


def inject_context_vars(app):
    from splent_io.splent_feature_edition_staff.services import EditionStaffService

    def _staff():
        return EditionStaffService()

    # `edition_staff` in templates: capability checks for hiding controls a
    # given user may not use (the enforcer is the real gate; this only tidies
    # the UI).
    return {"edition_staff": _staff()}
