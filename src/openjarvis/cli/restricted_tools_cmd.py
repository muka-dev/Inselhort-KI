"""``jarvis restricted-tools`` — gefährliche Werkzeuge bewusst freigeben."""

from __future__ import annotations

import time

import click

from openjarvis.security import restricted_tools as rt


def _fmt(ts: float) -> str:
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts))


@click.group("restricted-tools")
def restricted_tools() -> None:
    """Befehle ausführen, Dateien lesen, Web: standardmäßig GESPERRT.

    Freigabe nur mit doppelter Bestätigung und Zwei-Faktor-Code.
    """


@restricted_tools.command()
def status() -> None:
    """Zeigt, ob die Werkzeuge gesperrt sind."""
    st = rt.status()
    if st["unlocked"]:
        click.echo(f"FREIGEGEBEN bis {_fmt(st['until'])}")
    else:
        click.echo("GESPERRT (Standard)")
    click.echo(
        "2FA: " + ("eingerichtet" if st["twofa_ready"] else "nicht eingerichtet")
    )
    click.echo("Betroffen: " + ", ".join(sorted(rt.RESTRICTED_TOOLS)))


@restricted_tools.command()
def setup() -> None:
    """Richtet den 2FA-Code ein (Authenticator-App, einmalig)."""
    try:
        secret, uri = rt.begin_setup()
    except rt.RestrictedToolsError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Trage dieses Geheimnis in deine Authenticator-App ein")
    click.echo("(Konto manuell hinzufügen, zeitbasiert, 6 Stellen):\n")
    click.echo(f"  {secret}\n")
    click.echo(f"Oder per Link: {uri}\n")
    code = click.prompt("Aktueller 6-stelliger Code aus der App", type=str)
    try:
        recovery = rt.confirm_setup(code)
    except rt.RestrictedToolsError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("2FA ist eingerichtet.\n")
    click.echo("Wiederherstellungscodes (jeder nur einmal verwendbar):")
    click.echo("Bitte jetzt sicher aufschreiben. Sie werden nie wieder angezeigt.\n")
    for item in recovery:
        click.echo(f"  {item}")


@restricted_tools.command()
@click.option(
    "--hours",
    type=float,
    default=rt.DEFAULT_UNLOCK_HOURS,
    show_default=True,
    help=f"Dauer der Freigabe (höchstens {rt.MAX_UNLOCK_HOURS}).",
)
def unlock(hours: float) -> None:
    """Gibt die Werkzeuge zeitlich begrenzt frei (zwei Sätze + 2FA-Code)."""
    click.echo(
        "Mit diesen Werkzeugen kann das KI-Modell Befehle ausführen, Dateien "
        "lesen oder ändern und Anfragen ins Netz senden. Ein kleines Modell "
        "macht dabei Fehler. Notizen oder Dateien können das Modell außerdem "
        "mit versteckten Anweisungen steuern."
    )
    first = click.prompt(f'\nSchritt 1: tippe genau "{rt.ACK_FIRST}"', type=str)
    second = click.prompt(f'Schritt 2: tippe genau "{rt.ACK_SECOND}"', type=str)
    code = click.prompt("Schritt 3: aktueller 2FA-Code", type=str)
    try:
        until = rt.unlock(ack_first=first, ack_second=second, code=code, hours=hours)
    except rt.RestrictedToolsError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Freigegeben bis {_fmt(until)}. Server neu starten, dann sind sie da.")


@restricted_tools.command()
def lock() -> None:
    """Sperrt die Werkzeuge sofort (kein Code nötig)."""
    rt.lock()
    click.echo("Gesperrt.")
