"""``jarvis datalock`` — Datenbanken der Box verschlüsselt ablegen."""

from __future__ import annotations

import click

from openjarvis.security import datalock as dl


@click.group("datalock")
def datalock() -> None:
    """Datentresor: Datenbanken im Ruhezustand verschlüsseln (Ebene 2).

    Ersetzt NICHT die Plattenverschlüsselung (BitLocker/LUKS), ergänzt sie.
    """


@datalock.command()
def init() -> None:
    """Richtet den Tresor ein (einmalig, Passphrase festlegen)."""
    passphrase = click.prompt(
        "Neue Passphrase", hide_input=True, confirmation_prompt="Wiederholen"
    )
    try:
        dl.init(passphrase)
    except dl.DatalockError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Datentresor eingerichtet.")
    click.echo("Ohne diese Passphrase sind gesperrte Daten NICHT wiederherstellbar.")


@datalock.command()
def lock() -> None:
    """Sperrt alle Datenbanken (keine Passphrase nötig)."""
    try:
        n = dl.lock()
    except dl.DatalockError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"{n} Datei(en) verschlüsselt. Server vorher beenden!")


@datalock.command()
def unlock() -> None:
    """Entsperrt alle Datenbanken (Passphrase nötig)."""
    passphrase = click.prompt("Passphrase", hide_input=True)
    try:
        n = dl.unlock(passphrase)
    except dl.DatalockError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"{n} Datei(en) entschlüsselt.")


@datalock.command()
def status() -> None:
    """Zeigt, ob die Daten gesperrt sind."""
    click.echo("GESPERRT" if dl.is_locked() else "ENTSPERRT")
    from openjarvis.security.disk_check import disk_encrypted, status_text

    click.echo(f"Plattenverschlüsselung: {status_text(disk_encrypted())}")
    from openjarvis.security.idle_lock import last_autolock_failure

    fehler = last_autolock_failure()
    if fehler:
        click.echo(f"Letzte Auto-Sperre fehlgeschlagen: {fehler}", err=True)
