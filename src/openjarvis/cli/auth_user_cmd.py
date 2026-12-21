"""``jarvis auth-user`` — Login-Benutzer für Oberfläche und API verwalten."""

from __future__ import annotations

import click

from openjarvis.core.paths import get_config_dir
from openjarvis.security import accounts, totp


def _ask_password() -> str:
    return click.prompt(
        "Passwort (mindestens 12 Zeichen)",
        hide_input=True,
        confirmation_prompt="Passwort wiederholen",
    )


@click.group("auth-user")
def auth_user() -> None:
    """Benutzer für den Login (Passwort + Zwei-Faktor-Code) verwalten."""


@auth_user.command()
@click.argument("username")
def create(username: str) -> None:
    """Legt einen neuen Benutzer an."""
    try:
        if not accounts.valid_username(username):
            accounts.set_password(username, "x")  # löst die Namensmeldung aus
        if accounts.user_exists(username):
            raise accounts.AccountError(
                "Dieser Benutzer existiert schon. Passwort ändern: set-password."
            )
        accounts.create_user(username, _ask_password())
    except accounts.AccountError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Benutzer '{username}' angelegt.")
    click.echo(f"Nächster Schritt: jarvis auth-user setup-2fa {username}")


@auth_user.command("set-password")
@click.argument("username")
def set_password(username: str) -> None:
    """Ändert das Passwort eines bestehenden Benutzers."""
    if not accounts.user_exists(username):
        raise click.ClickException("Diesen Benutzer gibt es nicht. Zuerst: create.")
    try:
        accounts.set_password(username, _ask_password())
    except accounts.AccountError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        "Passwort geändert. Bereits angemeldete Sitzungen laufen bis zum Ablauf "
        "weiter; zum sofortigen Beenden den Server neu starten."
    )


@auth_user.command("setup-2fa")
@click.argument("username")
def setup_2fa(username: str) -> None:
    """Richtet den Zwei-Faktor-Code (Authenticator-App) ein."""
    if not accounts.user_exists(username):
        raise click.ClickException("Diesen Benutzer gibt es nicht. Zuerst: create.")
    state = get_config_dir() / f"totp-{username}.json"
    try:
        secret, uri = totp.begin_setup(state, username)
    except totp.TotpError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("Trage dieses Geheimnis in deine Authenticator-App ein")
    click.echo("(Konto manuell hinzufügen, zeitbasiert, 6 Stellen):\n")
    click.echo(f"  {secret}\n")
    click.echo(f"Oder per Link: {uri}\n")
    code = click.prompt("Aktueller 6-stelliger Code aus der App", type=str)
    try:
        recovery = totp.confirm_setup(state, code)
    except totp.TotpError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("2FA ist eingerichtet.\n")
    click.echo("Wiederherstellungscodes (jeder nur einmal verwendbar):")
    click.echo("Bitte jetzt sicher aufschreiben. Sie werden nie wieder angezeigt.\n")
    for item in recovery:
        click.echo(f"  {item}")
