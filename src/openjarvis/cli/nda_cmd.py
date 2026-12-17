"""``jarvis nda`` — lokale NDA-Aufbereitung (siehe docs/nda-workflow.md)."""

from __future__ import annotations

import click


@click.command(
    "nda",
    context_settings={"ignore_unknown_options": True},
    add_help_option=False,
)
@click.argument("args", nargs=-1, type=click.UNPROCESSED)
def nda(args: tuple[str, ...]) -> None:
    """Verkäuferunterlagen lokal aufbereiten (wie `python -m openjarvis.nda`)."""
    from openjarvis.nda.pipeline import main

    code = main(list(args) or ["--help"])
    raise SystemExit(code)
