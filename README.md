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
| editor      | adds, edits, publishes and deletes any event, moves one to another edition they hold a role in, edits the edition with its gallery, posters and sponsors, adopts the site-level events dated within it and manages its staff |
| author      | adds events, edits, publishes and deletes the ones they wrote, and moves them to another edition they hold a role in |
| contributor | adds events and edits the ones they wrote, as drafts while the event is in an edition they contribute to, and moves them to another edition they hold a role in |

Moving an event asks for what adding one in the destination asks for, so
nobody but the site administrator moves an event into an edition they hold
no role in. Taking events out of the site level, where an event with no
edition sits, or into it belongs to the site administrator, as do creating,
deleting and flagging an edition as the current one. Whoever saves an event
into an edition they are a contributor of saves it as a draft, also when
they move it there.

Adopting events is the one exception, and it is deliberate. On the editions
screen the editor of an edition may adopt the events with no edition dated
within it, which attaches every one of them to the edition. From then on
they are the edition's events, and its staff manage them like any other.
That is how an editor brings site-level events into their edition.

The edition selector of the events form offers each account the editions it
may add events to, and "No edition" to the site administrator only, so the
form offers no move that the save refuses. This feature answers the
`event-edition-choices` signal of `splent_feature_editions` for that.

The edit form of an edition sends its current edition flag, so a save by
anyone but the site administrator whose flag differs from the edition's own
gets 403 and changes nothing, and the form shows them the flag without
letting them change it.

The feature refines `splent_feature_events` with the author of each event
(`Event.created_by`), stamped with the account that adds it. The events
admin saves every column its form sends, so a save whose form names anyone
but the event's author, or for a new event anyone but the account adding it,
gets 403 and changes nothing. Only the site administrator names the author.

The staff are managed at `/admin/staff`, which lists the editions the
account may manage, and at `/admin/editions/<id>/staff`, where an email is
given a role in that edition (the account is created when it does not
exist). The site administrator manages every edition and an editor the ones
they edit; the Edition staff link in the sidebar is shown to exactly them.
Both need an active account, so a deactivated one whose session is still
live gets 403 on these screens and no link.

## Access

Two pieces decide who uses the events and editions admin, and neither of
those features knows about them. Both read the same list of screens,
`STAFF_ENDPOINTS` in `enforcer.py`, which names every screen the staff of an
edition may open and the check each one runs.

The enforcer narrows them. A `before_request` hook runs ahead of the screens
under `events.admin` and `editions.admin` and answers 403 when the account's
role in the edition at hand does not allow the action, such as an author
editing someone else's event, an editor opening another edition, anyone but
the site administrator creating an edition, or an author saving their event
into an edition they hold no role in. A deactivated account whose session is
still live gets 403 there, the site administrator's included. The gallery,
posters and sponsors screens of an edition ask for the same capability as
editing the edition, `manage_edition`, so only its editor opens them. The
enforcer refuses every account that is neither the site administrator nor on
the staff of some edition, a panel account with the `staff` role included,
and it refuses by default: a screen that is not in `STAFF_ENDPOINTS`, such
as one a later version of events or editions adds, stays closed to the staff
of an edition until it is added there with its check.

The access policy lets the staff in. The screens of events and editions ask
for a panel role (`admin` or `staff`), which the staff of an edition do not
have. In `init_feature` this feature registers `staff_of_some_edition` with
the framework's `register_access_policy`, for the endpoints under
`events.admin` and under `editions.admin`. It passes for the site
administrator before reading anything, so the roles let them in even when
the staff table cannot be read. On the screens in `STAFF_ENDPOINTS` it
answers True for an account that holds a role in some edition and False for
one that holds none, so a panel account with the `staff` role and no edition
gets 403 and does not see the Events and Editions links, which the enforcer
would answer with 403 anyway. Every other screen under those prefixes is one
the enforcer keeps for the site administrator, and there the policy refuses
everyone else, so a link or a control that asks for one of them, such as the
current edition flag of the editions form, is shown to the site
administrator only.

| Account                      | Events and editions admin | Events and Editions links |
|------------------------------|---------------------------|---------------------------|
| site administrator           | every screen              | shown                     |
| editor, author, contributor of an edition | what the role table allows in that edition | shown |
| `staff` role, no edition     | 403                       | hidden                    |
| deactivated account          | 403, or sent to log in when its session has ended | hidden |
| any other account            | 403                       | hidden                    |

Every other panel screen still asks for its own role, so the staff of an
edition reach the events and editions admin and nothing else. With versions
of events and editions that only ask for a login, the policy is never
consulted and the enforcer alone narrows those screens.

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
