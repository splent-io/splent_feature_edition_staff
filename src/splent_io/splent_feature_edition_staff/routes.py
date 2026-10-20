from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from splent_io.splent_feature_edition_staff import edition_staff_bp
from splent_io.splent_feature_edition_staff.services import ROLE_LABELS, ROLES
from splent_framework.db import db
from splent_framework.services.service_locator import service_proxy

staff_service = service_proxy("EditionStaffService")


def _editions():
    from splent_io.splent_feature_editions.models import Edition

    return Edition.query.order_by(Edition.starts_on.desc(), Edition.id.desc()).all()


def _edition_or_404(edition_id):
    from splent_io.splent_feature_editions.models import Edition

    edition = Edition.query.get(edition_id)
    if edition is None:
        abort(404)
    return edition


def _users_by_id(ids):
    from splent_io.splent_feature_auth.models import User

    return {u.id: u for u in User.query.filter(User.id.in_(ids)).all()} if ids else {}


def _require_admin_or_editor(edition_id):
    # A deactivated account with a live session manages no staff.
    if not staff_service.is_active_account(current_user):
        abort(403)
    if not (
        staff_service.is_admin(current_user)
        or staff_service.can(current_user, "manage_staff", edition_id)
    ):
        abort(403)


@edition_staff_bp.route("/admin/staff", methods=["GET"])
@login_required
def admin_index():
    """Editions with their staff. The administrator sees every edition; an
    editor sees the ones they run. Both need an active account."""
    if not staff_service.is_active_account(current_user):
        abort(403)
    editions = _editions()
    if not staff_service.is_admin(current_user):
        mine = set(staff_service.editor_editions(current_user))
        editions = [e for e in editions if e.id in mine]
        if not editions:
            abort(403)
    counts = {e.id: len(staff_service.list_for_edition(e.id)) for e in editions}
    return render_template(
        "edition_staff/admin/index.html", editions=editions, counts=counts
    )


@edition_staff_bp.route("/admin/editions/<int:edition_id>/staff", methods=["GET"])
@login_required
def admin_edition(edition_id):
    _require_admin_or_editor(edition_id)
    edition = _edition_or_404(edition_id)
    rows = staff_service.list_for_edition(edition_id)
    users = _users_by_id([r.user_id for r in rows])
    staff = [(r, users.get(r.user_id)) for r in rows]
    return render_template(
        "edition_staff/admin/edition.html",
        edition=edition,
        staff=staff,
        roles=[(r, ROLE_LABELS[r]) for r in ROLES],
    )


@edition_staff_bp.route(
    "/admin/editions/<int:edition_id>/staff/assign", methods=["POST"]
)
@login_required
def admin_assign(edition_id):
    _require_admin_or_editor(edition_id)
    _edition_or_404(edition_id)
    from splent_io.splent_feature_auth.models import User

    email = (request.form.get("email") or "").strip().lower()
    role = (request.form.get("role") or "author").strip()
    if role not in ROLES:
        role = "author"
    if not email:
        flash("An email address is required.", "danger")
        return redirect(url_for("edition_staff.admin_edition", edition_id=edition_id))

    user = User.query.filter_by(email=email).first()
    created = False
    if user is None:
        # Create the account inline (WordPress "Add New User"). A password is
        # required; the person changes it later.
        password = (request.form.get("password") or "").strip()
        if len(password) < 6:
            flash("New users need a password of at least 6 characters.", "danger")
            return redirect(
                url_for("edition_staff.admin_edition", edition_id=edition_id)
            )
        user = User(email=email, password=password, active=True, role="user")
        db.session.add(user)
        db.session.commit()
        created = True

    staff_service.assign(user.id, edition_id, role)
    flash(
        (
            f"Created {email} and assigned as {ROLE_LABELS[role]}."
            if created
            else f"{email} is now {ROLE_LABELS[role]} of this edition."
        ),
        "success",
    )
    return redirect(url_for("edition_staff.admin_edition", edition_id=edition_id))


@edition_staff_bp.route(
    "/admin/editions/<int:edition_id>/staff/<int:user_id>/revoke", methods=["POST"]
)
@login_required
def admin_revoke(edition_id, user_id):
    _require_admin_or_editor(edition_id)
    staff_service.revoke(user_id, edition_id)
    flash("Removed from this edition's staff.", "success")
    return redirect(url_for("edition_staff.admin_edition", edition_id=edition_id))
