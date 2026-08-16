"""
CLI commands contributed by splent_feature_edition_staff.

These commands are auto-discovered by the framework and exposed in the
SPLENT CLI under the ``feature:edition_staff`` group.

Usage::

    splent feature:edition_staff hello
"""

import click


@click.command("hello")
def hello():
    """Example command — replace with your own."""
    click.echo("  Hello from splent_feature_edition_staff!")


cli_commands = [hello]
