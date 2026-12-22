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
@click.option(
    "--neu-anlegen",
    is_flag=True,
    help="Neuen Tresor trotz vernichtetem Schlüssel/alten .enc-Dateien anlegen.",
)
def init(neu_anlegen: bool) -> None:
    """Richtet den Tresor ein (einmalig, Passphrase festlegen)."""
    if neu_anlegen:
        click.echo("ACHTUNG: Alte verschlüsselte Daten bleiben für immer unbrauchbar.")
        satz = click.prompt(f"Zur Bestätigung eingeben: {dl.NEW_SENTENCE}\n")
        if satz != dl.NEW_SENTENCE:
            raise click.ClickException("Bestätigung falsch. Nichts wurde geändert.")
    passphrase = click.prompt(
        "Neue Passphrase", hide_input=True, confirmation_prompt="Wiederholen"
    )
    try:
        dl.init(passphrase, force_new=neu_anlegen)
    except dl.DatalockError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Datentresor eingerichtet.")
    from openjarvis.security.datalock import _operator_secret_hash

    if _operator_secret_hash() is None:
        click.echo(
            "Hinweis: 2FA ist noch nicht eingerichtet. Bitte zuerst "
            "'jarvis restricted-tools setup' ausführen; ohne 2FA ist ein Umzug "
            "auf andere Hardware nicht abgesichert."
        )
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
    """Entsperrt alle Datenbanken (Passphrase, auf neuer Hardware auch 2FA)."""
    passphrase = click.prompt("Passphrase", hide_input=True)
    code = None
    try:
        needs = dl.needs_host_code()
        first_bind = dl.host_state() == "ungebunden"
    except dl.DatalockError as exc:
        raise click.ClickException(str(exc)) from exc
    if needs:
        click.echo(dl.HOST_MSG)
        code = click.prompt("2FA-Code", hide_input=True)
    try:
        n = dl.unlock(passphrase, code=code)
    except dl.DatalockError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"{n} Datei(en) entschlüsselt.")
    if needs:
        click.echo("Der Tresor ist jetzt an diese Hardware gebunden.")
    elif first_bind:
        click.echo(
            "Hinweis: Die Schlüsseldatei war noch nicht an einen Rechner gebunden; "
            "sie ist jetzt an diese Hardware gebunden."
        )


@datalock.command("crypto-erase")
@click.option(
    "--nach",
    "nach",
    type=int,
    required=True,
    help="Schlüssel nach N Passphrase-Fehlversuchen vernichten (3-20; 0 = aus).",
)
def crypto_erase(nach: int) -> None:
    """Schaltet die Schlüsselvernichtung nach Fehlversuchen ein oder aus."""
    sentence = ""
    if nach:
        click.echo(
            "ACHTUNG: Nach so vielen falschen Passphrasen wird der Schlüssel "
            "UNWIEDERBRINGLICH vernichtet. Die Daten sind dann für immer verloren."
        )
        sentence = click.prompt(f"Zur Bestätigung eingeben: {dl.ERASE_SENTENCE}\n")
    passphrase = click.prompt("Passphrase", hide_input=True)
    try:
        dl.set_crypto_erase(nach, passphrase, sentence)
    except dl.DatalockError as exc:
        raise click.ClickException(str(exc)) from exc
    if nach:
        click.echo(
            f"Crypto-Erase ist AKTIV: Schlüssel wird nach {nach} aufeinanderfolgenden "
            "falschen Passphrasen vernichtet."
        )
        click.echo(
            "WARNUNG: Die Passphrase und die Wiederherstellungscodes auf Papier "
            "sind die EINZIGE Sicherung. Bewahren Sie sie getrennt von der Box auf."
        )
    else:
        click.echo("Crypto-Erase ist ausgeschaltet.")


@datalock.command()
def status() -> None:
    """Zeigt, ob die Daten gesperrt sind."""
    if dl.is_erased():
        click.echo("SCHLÜSSEL VERNICHTET: Die Daten sind unwiederbringlich verloren.")
        return
    click.echo("GESPERRT" if dl.is_locked() else "ENTSPERRT")
    n = dl.crypto_erase_after()
    click.echo(
        f"Crypto-Erase: nach {n} Fehlversuchen (Fehlversuche: {dl.failure_count()})"
        if n
        else "Crypto-Erase: aus"
    )
    try:
        hs = dl.host_state()
        click.echo(
            "Host: "
            + {"gebunden": "gebunden", "anderer Host": "anderer Host"}.get(
                hs, "noch nicht gebunden"
            )
        )
    except dl.DatalockError:
        pass
    from openjarvis.security.disk_check import disk_encrypted, status_text

    click.echo(f"Plattenverschlüsselung: {status_text(disk_encrypted())}")
    from openjarvis.security.idle_lock import last_autolock_failure

    fehler = last_autolock_failure()
    if fehler:
        click.echo(f"Letzte Auto-Sperre fehlgeschlagen: {fehler}", err=True)
