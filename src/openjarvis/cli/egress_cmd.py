"""``jarvis egress`` — Datenverkehr nach draußen bewusst und befristet freigeben."""

from __future__ import annotations

import time

import click

from openjarvis.security import egress as eg


def _fmt(ts: float) -> str:
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))


@click.group("egress")
def egress() -> None:
    """Netzwächter: Standard ist KEIN Ausgang ins Internet.

    Freigabe nur mit Bestätigungssatz und Zwei-Faktor-Code, höchstens 24 Stunden.
    """


@egress.command()
@click.argument("host")
@click.option(
    "--hours",
    type=float,
    default=1.0,
    show_default=True,
    help=f"Dauer der Freigabe (höchstens {eg.MAX_HOURS}).",
)
def allow(host: str, hours: float) -> None:
    """Erlaubt Verkehr zu genau diesem Host (kein Platzhalter, keine Subdomain)."""
    click.echo(
        f"Damit dürfen Daten die Box in Richtung {host} verlassen. "
        "Nur freigeben, wenn das wirklich gewollt ist."
    )
    ack = click.prompt(f'Tippe genau "{eg.ACK}"', type=str)
    code = click.prompt("Aktueller 2FA-Code", type=str)
    try:
        until = eg.allow(host, hours=hours, code=code, ack=ack)
    except eg.EgressError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Freigegeben bis {_fmt(until)}: {host}")


@egress.command()
@click.argument("host", required=False)
def revoke(host: str | None) -> None:
    """Nimmt eine Freigabe (ohne Angabe: alle) sofort zurück. Kein Code nötig."""
    eg.revoke(host)
    click.echo(f"Freigabe zurückgenommen: {host or 'alle'}")


@egress.command()
def status() -> None:
    """Zeigt die aktuellen Freigaben."""
    st = eg.status()
    entries = st["allowed"]
    if not entries:
        click.echo("Kein Ausgang freigegeben (Standard).")
    for e in entries:
        click.echo(f"{e['host']} ({', '.join(e['ips'])}) bis {_fmt(e['until'])}")
    if not eg.block_egress_configured():
        click.echo("Hinweis: [security] block_egress ist in der Konfiguration aus.")


@egress.command()
@click.option("--limit", default=20, show_default=True, help="Anzahl Einträge.")
def log(limit: int) -> None:
    """Zeigt die letzten Verbindungsversuche nach draußen."""
    rows = eg.read_log(limit)
    if not rows:
        click.echo("Keine Einträge.")
    for r in rows:
        mark = "ERLAUBT " if r.get("allowed") else "BLOCKIERT"
        click.echo(f"{_fmt(r.get('ts', 0))} {mark} {r.get('host')}:{r.get('port')}")
