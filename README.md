# splent_feature_edition_staff

The `edition_staff` feature of a [SPLENT](https://splent.io) product line.

A SPLENT feature is a Python package that a product composes with others.
Its models, routes, services, templates and hooks are registered when the
product starts. What this feature provides and requires is listed in the
`[tool.splent.contract]` section of `pyproject.toml`, which
`splent feature:contract --write` keeps in sync with the source.

## What it does

Editorial roles scoped to one edition, in the WordPress manner. A person is
the editor, an author or a contributor of an edition, and only of that
edition; their account keeps the plain role `user`. The site administrator
(role `admin`) is never stored per edition and passes every check.

| Role        | In the events and editions admin of their edition               |
|-------------|----------------------------------------------------------------|
| editor      | adds, edits, publishes and deletes any event, edits the edition, adopts its events and manages its staff |
| author      | adds events, and edits, publishes and deletes the ones they wrote |
| contributor | adds events and edits the ones they wrote, always as drafts      |

Creating, deleting or flagging an edition as the current one stays with the
site administrator. The feature refines `splent_feature_events` with the
author of each event (`Event.created_by`), stamped when the event is
created.

The staff are managed at `/admin/staff`, which lists the editions the
account may manage, and at `/admin/editions/<id>/staff`, where an email is
given a role in that edition (the account is created when it does not
exist). The site administrator manages every edition and an editor the ones
they edit; the Edition staff link in the sidebar is shown to exactly them.

## Access

Two pieces decide who uses the events and editions admin, and neither of
those features knows about them.

The access policy lets the staff in. The screens of events and editions ask
for a panel role (`admin` or `staff`), which the staff of an edition do not
have. In `init_feature` this feature registers `staff_of_some_edition` with
the framework's `register_access_policy`, for the endpoints under
`events.admin` and under `editions.admin`. It answers True for an account
that holds a role in some edition, so the screens and their sidebar links
let it in, and None for every other account, so the roles decide for them
as they would without this feature.

The enforcer narrows them. A `before_request` hook runs ahead of those
screens and answers 403 when the account's role in the edition at hand does
not allow the action, such as an author editing someone else's event, an
editor opening another edition, or anyone but the site administrator
creating an edition. It refuses every account that is neither the site
administrator nor on the staff of some edition, a panel account with the
`staff` role included. The gallery, posters and sponsors screens of an
edition are open to anyone on the staff of some edition.

Every other panel screen still asks for its own role, so the staff of an
edition reach the events and editions admin and nothing else. With versions
of events and editions that only ask for a login, the policy is never
consulted and the enforcer alone narrows those screens as it always did.

## Use it in a product

```bash
splent feature:add splent_feature_edition_staff
```

## Develop

```bash
splent feature:test splent_feature_edition_staff
splent feature:contract splent_feature_edition_staff
```

## Release

```bash
splent feature:release splent_feature_edition_staff --dry-run --bump patch
splent feature:release splent_feature_edition_staff
```

The first command rehearses the release and changes nothing. The second
publishes it to the git forge and to PyPI, and a PyPI version is permanent.
