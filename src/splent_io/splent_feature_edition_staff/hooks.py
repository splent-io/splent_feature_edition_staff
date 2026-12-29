"""Sidebar link to the edition-staff manager, shown to the administrator and
to anyone who is an editor of some edition (they can manage their staff)."""

from flask import request, url_for
from flask_babel import gettext as _
from flask_login import current_user

from splent_framework.hooks.template_hooks import register_template_hook
from splent_framework.services.service_locator import service_proxy


def staff_admin_link():
    try:
        svc = service_proxy("EditionStaffService")
        if not svc.manages_staff_anywhere(current_user):
            return ""
    except Exception:
        return ""
    active = (
        "active"
        if request.endpoint
        and (
            request.endpoint.startswith("edition_staff.")
            or "staff" in (request.endpoint or "")
        )
        else ""
    )
    return (
        f'<li class="sidebar-item {active}">'
        f'<a class="sidebar-link" href="{url_for("edition_staff.admin_index")}">'
        '<i class="align-middle" data-feather="users"></i> '
        f'<span class="align-middle">{_("Edition staff")}</span>'
        "</a>"
        "</li>"
    )


register_template_hook("layout.authenticated_sidebar", staff_admin_link)
