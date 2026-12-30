"""Datentresor (Ebene 2): Datenbanken der Box im Ruhezustand verschlüsseln.

Aufbau: ``init`` erzeugt ein X25519-Schlüsselpaar. Der öffentliche Schlüssel
liegt im Klartext in ``datalock-key.json``, der private ist mit AES-256-GCM
unter einem per scrypt aus der Passphrase abgeleiteten Schlüssel verpackt.
``lock`` braucht deshalb KEINE Passphrase (Auto-Sperre ist möglich); nur
``unlock`` braucht sie.

Dateiformat ``<name>.enc``::

    b"OJLK1" + ephemerer öffentlicher Schlüssel (32) + Nonce (12)
    + AES-256-GCM(Klartext) + Tag

Der Schlüssel entsteht je Datei per ECDH (ephemeral ↔ Tresor-Schlüssel) und
HKDF-SHA256; der Dateiname (in Unterordnern der relative Pfad mit ``/``) ist als
Zusatzdaten (AAD) gebunden. Welche Dateien dazugehören, steht in
``datalock_files``.

Zwei Begriffe: ``is_locked`` = es gibt verschlüsselte (oder halb bearbeitete)
Dateien, der Server darf nicht starten. ``is_fully_locked`` = zusätzlich liegt
kein Klartext mehr da. Nur dann gilt der Tresor als GESPERRT.

``lock`` je Datenbank samt Begleitdateien (oder Einzeldatei):

1. Klartext in ``<name>.locking`` umbenennen. Ist eine Datei belegt, wird alles
   zurückbenannt, die Gruppe als „noch offen“ gemeldet und weitergemacht.
2. ``<name>.enc.tmp`` schreiben (fsync), dann per ``replace`` aktivieren.
3. Erst danach ``.locking`` mit Nullen überschreiben und löschen.

Nach einem Abbruch räumt der nächste ``lock``/``unlock`` auf: ``.locking`` ohne
``.enc`` ist der einzige Bestand und wird zurückbenannt, ``.locking`` neben einer
``.enc`` wird vernichtet, ``.enc.tmp`` ist unvollständig und wird verworfen.
Bleibt Klartext übrig, wirft ``lock`` ``LockIncomplete`` (nie ein Erfolg);
erneutes ``lock`` macht dort weiter.

Klartext UND ``.enc`` desselben Namens gibt es nur, wenn ein Programm die Datei
im gesperrten Zustand neu angelegt hat. Die ``.enc`` wird NIE ersetzt; ``lock``
legt den Klartext (samt Begleitdateien) als ``<stamm>.konflikt-<zeit>…`` ab,
``unlock`` stellt beide Fassungen wieder her.

``unlock`` schreibt erst alle Dateien als ``<name>.entsperrt.tmp``, dann das
Protokoll ``datalock-unlock.json`` und benennt erst dann um. Bricht es vorher ab,
ist nichts verändert; danach führt der nächste Lauf es zu Ende.

Host-Bindung (Ebene 5): ``init`` speichert den Fingerabdruck des Rechners
(``host_fp``). Weicht er beim ``unlock`` ab, ist zusätzlich ein gültiger
Betreiber-2FA-Code nötig; danach wird neu gebunden und in ``hostbind.log``
protokolliert. Das ist eine Richtlinienprüfung neben den Daten, KEINE
kryptografische Bindung: Wer Plattenabbild und Passphrase hat, kann die
Schlüsseldatei ändern (siehe ``hostbind``). Alte Schlüsseldateien ohne
``host_fp`` werden beim ersten erfolgreichen ``unlock`` gebunden.

Zusätzlich steht ``totp_sha256`` (SHA-256 des Betreiber-2FA-Geheimnisses) in der
Schlüsseldatei, sobald 2FA bestätigt ist (bei ``init``, sonst beim nächsten
erfolgreichen ``unlock``; ein ``unlock`` auf demselben Rechner übernimmt auch ein
neu eingerichtetes 2FA). Auf einem neuen Rechner muss das 2FA-Geheimnis in
``restricted-tools-2fa.json`` dazu passen; sonst wird abgelehnt, ohne einen Code
zu verbrauchen. So kann niemand mit Platte und Passphrase einfach ein eigenes
2FA einrichten. Auch das ist nur Richtlinie: Wer ``datalock-key.json``
bearbeitet (``host_fp``, ``totp_sha256``), umgeht sie.

Notfallweg (Konfigurationsordner verloren oder Neuinstallation): Mit der
Passphrase die Felder ``host_fp`` und ``totp_sha256`` von Hand aus
``datalock-key.json`` entfernen; der nächste ``unlock`` bindet neu.
Statt des 2FA-Codes wird auch ein Wiederherstellungscode angenommen.

Crypto-Erase (optional, Standard aus): ``crypto_erase_after = N`` (3..20, 0 = aus)
steht in ``datalock-state.json`` im Konfigurationsordner (NICHT in config.toml:
es gibt keinen TOML-Schreibweg, und eine zweite Quelle würde nur Widersprüche
erzeugen). Zählregeln:

* Es zählen nur falsche PASSPHRASEN. Falscher 2FA-/Wiederherstellungscode und
  Host-Ablehnung zählen NICHT (ein gestohlenes Telefon darf kein Löschwerkzeug
  sein; Ziel ist, wer die Passphrase nicht kennt). Eine richtige Passphrase
  setzt den Zähler auf 0 zurück.
* Der Zähler wird VOR der Prüfung geschrieben (fsync, atomar, 0o600). Wer den
  Prozess mitten im Versuch abbricht, gewinnt keinen freien Versuch.
* Beim N-ten Fehlversuch wird ``datalock-key.json`` mit Nullen gleicher Länge
  überschrieben, per fsync gesichert und gelöscht; ``datalock-erase.log``
  erhält eine JSON-Zeile (ts, reason). Die ``.enc``-Dateien bleiben, sind ohne
  Schlüssel aber wertlos. Danach melden ``unlock`` und ``status`` den
  vernichteten Zustand statt „Falsche Passphrase“.
* Einschalten braucht Bestätigungssatz UND richtige Passphrase (eine falsche
  zählt dort nur dann als Fehlversuch, wenn Crypto-Erase bereits scharf ist). Wer
  ``datalock-state.json`` löscht, setzt den Zähler zurück, braucht dazu aber
  Dateizugriff (Ebene 1 schützt).
* Zähler, Prüfung und Löschen laufen unter einer prozessübergreifenden Sperre
  (``datalock-state.lock``, O_EXCL, veraltet nach 30 s): parallele Versuche
  gehen nicht verloren und der Schlüssel wird genau einmal vernichtet. Die
  Erase-Marke (``datalock-erase.log``) wird VOR dem Überschreiben geschrieben.
* Ein neuer Tresor nach Erase braucht ``init(force_new=True)`` (CLI:
  ``init --neu-anlegen``); das setzt Zähler und Schwelle zurück und legt die
  Marke als ``datalock-erase.log.alt`` ab. Alte ``.enc``-Dateien bleiben
  unbrauchbar.

Hinweis: Überschreiben mit Nullen ist auf SSDs und Journaling-Dateisystemen
NICHT verlässlich. Die Plattenverschlüsselung (Ebene 1) bleibt Pflicht.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Callable, Iterator

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from openjarvis.security import hostbind
from openjarvis.security.datalock_files import (
    ENC,
    MAGIC,
    UNLOCK_TMP,
    WORK,
    Entry,
    family,
    fsync_dir,
    konflikt_name,
    open_inodes,
    scan,
    vault_lock,
)

KEY_FILE = "datalock-key.json"
STATE_FILE = "datalock-state.json"
UNLOCK_JOURNAL = "datalock-unlock.json"
ERASE_LOG = "datalock-erase.log"
ERASE_SENTENCE = "ICH WEISS, DASS DIE DATEN DANN VERLOREN SIND"
ERASE_MIN, ERASE_MAX = 3, 20
_HKDF_INFO = b"inselhort-datalock-v1"
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
_HEADER = len(MAGIC) + 32 + 12


class DatalockError(RuntimeError):
    """Datentresor-Aktion fehlgeschlagen."""


class LockIncomplete(DatalockError):
    """``lock`` lief, aber Klartext ist übrig. ``remaining``: Name → Grund."""

    def __init__(self, count: int, remaining: dict[str, str]) -> None:
        self.count = count
        self.remaining = remaining
        names = sorted(remaining)
        more = f" und {len(names) - 8} weitere" if len(names) > 8 else ""
        super().__init__(
            f"Der Tresor ist NICHT vollständig gesperrt ({count} Datei(en) "
            f"verschlüsselt). Noch im Klartext: {', '.join(names[:8])}{more} "
            f"({remaining[names[0]]}). Programme beenden, die diese Dateien "
            "benutzen, und 'jarvis datalock lock' erneut ausführen."
        )


def _dir(data_dir: Path | None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    from openjarvis.core.paths import get_config_dir

    return get_config_dir()


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _check_pass(passphrase: str) -> bytes:
    if not isinstance(passphrase, str) or not passphrase.strip():
        raise DatalockError("Die Passphrase darf nicht leer sein.")
    return passphrase.encode("utf-8")


def _kek(passphrase: bytes, salt: bytes) -> bytes:
    return hashlib.scrypt(
        passphrase, salt=salt, dklen=32, maxmem=128 * 1024 * 1024, **_SCRYPT
    )


def _write_sync(path: Path, data: bytes) -> None:
    with open(path, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover - Windows
        pass


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":  # Schlüssel-/Zustandsdatei: parallele Schreiber
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    else:
        tmp = path.with_name(path.name + ".tmp")
    _write_sync(tmp, data)
    tmp.replace(path)


NEW_SENTENCE = "ICH WEISS, DASS ALTE DATEN UNBRAUCHBAR BLEIBEN"


def init(
    passphrase: str, *, data_dir: Path | None = None, force_new: bool = False
) -> None:
    """Legt den Tresor-Schlüssel an (einmalig).

    Nach einem Crypto-Erase oder bei vorhandenen ``*.enc``-Dateien nur mit
    ``force_new=True``: Die alten Dateien bleiben dann dauerhaft unbrauchbar.
    """
    pw = _check_pass(passphrase)
    d = _dir(data_dir)
    key_path = d / KEY_FILE
    if key_path.exists():
        raise DatalockError("Der Datentresor ist bereits eingerichtet.")
    erased = (d / ERASE_LOG).exists()
    old_enc = is_locked(d)
    if (erased or old_enc) and not force_new:
        raise DatalockError(
            "Es gibt noch "
            + ("einen vernichteten Schlüssel" if erased else "verschlüsselte Dateien")
            + ", die zu keinem neuen Schlüssel passen würden: Die alten Daten "
            "blieben für immer unbrauchbar. Nur mit ausdrücklicher Bestätigung "
            "neu anlegen ('jarvis datalock init --neu-anlegen')."
        )
    priv = X25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    raw = priv.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    wrapped = AESGCM(_kek(pw, salt)).encrypt(nonce, raw, pub)
    state = {
        "version": 2,
        "host_fp": hostbind.host_fingerprint(),
        **({"totp_sha256": h} if (h := _operator_secret_hash()) else {}),
        "public": _b64(pub),
        "public_sha256": hashlib.sha256(pub).hexdigest(),
        "salt": _b64(salt),
        "nonce": _b64(nonce),
        "wrapped": _b64(wrapped),
        "scrypt": _SCRYPT,
    }
    # Erst Altlasten (Marke, Zähler) abräumen, DANN den Schlüssel schreiben:
    # bricht init dazwischen ab, bleibt höchstens „nicht eingerichtet“ zurück.
    _retire_erase_state(d)
    _write_atomic(key_path, json.dumps(state).encode("utf-8"))


def _retire_erase_state(d: Path) -> None:
    with _state_lock(d):
        if _state_path(d).exists():
            st = _read_state(d)
            st["failures"] = 0
            st["crypto_erase_after"] = 0
            _write_state(d, st)
        log = d / ERASE_LOG
        if log.exists():
            with open(d / (ERASE_LOG + ".alt"), "a", encoding="utf-8") as fh:
                fh.write(log.read_text(encoding="utf-8"))
            log.unlink(missing_ok=True)


def _state_path(d: Path) -> Path:
    return d / STATE_FILE


def _read_state(d: Path) -> dict:
    try:
        data = json.loads(_state_path(d).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


STATE_UNREADABLE_MSG = (
    "Die Zustandsdatei (datalock-state.json) ist gerade nicht lesbar. "
    "Es wurde nichts geprüft und nichts gezählt; bitte erneut versuchen."
)


STATE_CORRUPT_MSG = (
    "Die Zustandsdatei (datalock-state.json) ist beschädigt. Zum Schutz wird keine "
    "Passphrase geprüft. Datei prüfen oder bewusst löschen; dabei werden "
    "Crypto-Erase und Fehlversuchszähler zurückgesetzt."
)


def _read_state_strict(d: Path) -> dict:
    """Wie ``_read_state``, aber ohne stilles Scheitern bei Lesefehlern.

    Fehlt die Datei: {} (noch kein Zustand). Defektes JSON oder kein Objekt:
    DatalockError (fail-closed), damit eine beschädigte Datei Crypto-Erase nicht
    still abschaltet. Es wird dann nichts geprüft, nichts gezählt und nichts
    gelöscht. Anderer OSError (z. B. Virenscanner hält die Datei): 5 Versuche à
    50 ms, dann ebenfalls DatalockError.
    """
    for attempt in range(5):
        try:
            data = json.loads(_state_path(d).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
            break
        except FileNotFoundError:
            return {}
        except ValueError:
            break
        except OSError:
            if attempt < 4:
                time.sleep(0.05)
    else:
        if (d / KEY_FILE).exists():
            raise DatalockError(STATE_UNREADABLE_MSG)
        return {}
    if (d / KEY_FILE).exists():
        raise DatalockError(STATE_CORRUPT_MSG)
    return {}


def _pos_int(state: dict, name: str) -> int:
    v = state.get(name, 0)
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _write_state(d: Path, state: dict) -> None:
    _write_atomic(_state_path(d), json.dumps(state).encode("utf-8"))


def crypto_erase_after(data_dir: Path | None = None) -> int:
    """Konfigurierte Schwelle (0 = aus)."""
    v = _read_state(_dir(data_dir)).get("crypto_erase_after", 0)
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def failure_count(data_dir: Path | None = None) -> int:
    """Aktuelle Zahl aufeinanderfolgender Passphrase-Fehlversuche."""
    v = _read_state(_dir(data_dir)).get("failures", 0)
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def _key_id(d: Path) -> str:
    """public_sha256 der Schlüsseldatei, '' wenn fehlt/unlesbar (z. B. Nullen)."""
    try:
        v = json.loads((d / KEY_FILE).read_text(encoding="utf-8")).get("public_sha256")
        return v if isinstance(v, str) else ""
    except (OSError, ValueError, AttributeError):
        return ""


def _marker_key_id(d: Path) -> str:
    try:
        lines = (d / ERASE_LOG).read_text(encoding="utf-8").splitlines()
        return str(json.loads(lines[0]).get("key_sha256", "")) if lines else ""
    except (OSError, ValueError, AttributeError):
        return ""


def _fresh_key_behind_marker(d: Path) -> bool:
    """Neuer Schlüssel (andere Kennung als in der Marke) hinter alter Marke?"""
    cur, old = _key_id(d), _marker_key_id(d)
    return bool(cur) and bool(old) and cur != old


def is_erased(data_dir: Path | None = None) -> bool:
    """Wurde der Schlüssel per Crypto-Erase vernichtet (Marke vorhanden)?

    Eine veraltete Marke hinter einem NEUEN Schlüssel (Absturz in ``init``)
    zählt nicht.
    """
    d = _dir(data_dir)
    return (d / ERASE_LOG).exists() and not _fresh_key_behind_marker(d)


ERASED_MSG = (
    "Der Tresor-Schlüssel wurde nach zu vielen Fehlversuchen vernichtet. "
    "Die verschlüsselten Daten sind unwiederbringlich verloren."
)
_LOCK_STALE = 30.0  # weit über der Haltezeit (scrypt ~0,1-0,3 s)
_LOCK_WAIT = 60.0


def _read_lock(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


@contextlib.contextmanager
def _state_lock(d: Path):
    """Prozessübergreifende Sperre (O_EXCL-Datei mit Nonce).

    Unter Windows meldet ein Wettbewerber (Datei gerade gelöscht/geöffnet)
    PermissionError statt FileExistsError: auch das heißt „belegt“. Veraltete
    Sperren (> 30 s) werden nur gebrochen, wenn sie noch dieselbe Nonce tragen;
    Freigabe löscht nur die eigene Nonce. Restrisiko: zwischen erneutem Lesen
    und Löschen kann ein Dritter die Sperre übernehmen (Fenster Mikrosekunden,
    nur nach 30 s Stillstand eines Halters).
    """
    d.mkdir(parents=True, exist_ok=True)
    path = d / "datalock-state.lock"
    token = f"{os.getpid()}:{secrets.token_hex(8)}"
    deadline = time.monotonic() + _LOCK_WAIT
    perm_since: float | None = None
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except OSError as exc:
            busy = isinstance(exc, (FileExistsError, PermissionError)) or (
                getattr(exc, "winerror", None) in (5, 32)
            )
            if not busy:
                raise DatalockError(
                    f"Sperrdatei {path} konnte nicht angelegt werden: "
                    f"{exc.strerror or exc}"
                ) from exc
            if isinstance(exc, PermissionError) and not path.exists():
                perm_since = perm_since or time.monotonic()
                if time.monotonic() - perm_since > 3.0:
                    raise DatalockError(
                        f"Das Datenverzeichnis {d} ist nicht beschreibbar "
                        f"({exc.strerror or exc}). Bitte Rechte prüfen."
                    ) from exc
            else:
                perm_since = None
            try:
                if time.time() - path.stat().st_mtime > _LOCK_STALE:
                    seen = _read_lock(path)
                    if seen is not None and _read_lock(path) == seen:
                        with contextlib.suppress(OSError):
                            path.unlink()
                        continue
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise DatalockError(
                    "Der Tresor ist gerade durch einen anderen Vorgang gesperrt."
                ) from None
            time.sleep(0.02)
            continue
        try:
            os.write(fd, token.encode("ascii"))
        finally:
            os.close(fd)
        break
    try:
        yield
    finally:
        if _read_lock(path) == token:
            with contextlib.suppress(OSError):
                path.unlink()


def _unwrap(key: dict, pw: bytes) -> X25519PrivateKey:
    raw_priv = AESGCM(_kek(pw, base64.b64decode(key["salt"]))).decrypt(
        base64.b64decode(key["nonce"]),
        base64.b64decode(key["wrapped"]),
        base64.b64decode(key["public"]),
    )
    return X25519PrivateKey.from_private_bytes(raw_priv)


def _erase_key(d: Path, reason: str) -> None:
    """Vernichtet den Schlüssel (idempotent): Marke, dann Nullen, dann löschen."""
    log = d / ERASE_LOG
    if log.exists() and _fresh_key_behind_marker(d):
        return  # veraltete Marke: den neuen Schlüssel nie zerstören
    if not log.exists():
        line = json.dumps(
            {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "reason": reason,
                "key_sha256": _key_id(d),
            }
        )
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
            fh.flush()
            os.fsync(fh.fileno())
    path = d / KEY_FILE
    problem: OSError | None = None
    try:
        size = path.stat().st_size
        with open(path, "r+b") as fh:
            fh.write(b"\x00" * size)
            fh.flush()
            os.fsync(fh.fileno())
    except FileNotFoundError:
        pass
    except OSError as exc:
        problem = exc
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        problem = problem or exc
    if problem is not None:
        raise DatalockError(
            ERASED_MSG + f" (Hinweis: Überschreiben/Löschen meldete: {problem})"
        ) from problem


def _verify_passphrase(d: Path, key: dict, pw: bytes) -> X25519PrivateKey:
    """Prüft die Passphrase; zählt Fehlversuche (Zähler VOR der Prüfung)."""
    with _state_lock(d):
        if is_erased(d):  # anderer Vorgang war schneller: Rest zu Ende bringen
            _erase_key(d, "")
            raise DatalockError(ERASED_MSG)
        state = _read_state_strict(d)  # unter der Sperre, ohne stilles Scheitern
        limit = _pos_int(state, "crypto_erase_after")
        if limit:
            state["failures"] = _pos_int(state, "failures") + 1
            _write_state(d, state)
        try:
            priv = _unwrap(key, pw)
        except (InvalidTag, ValueError) as exc:
            if limit and state["failures"] >= limit:
                _erase_key(d, f"{state['failures']} aufeinanderfolgende Fehlversuche")
                raise DatalockError(
                    "Zu viele Fehlversuche: Der Tresor-Schlüssel wurde vernichtet. "
                    "Die Daten sind unwiederbringlich verloren."
                ) from exc
            msg = "Falsche Passphrase."
            if limit:
                msg += (
                    f" Noch {limit - state['failures']} Versuch(e), danach wird "
                    "der Schlüssel vernichtet."
                )
            raise DatalockError(msg) from exc
        if limit:
            state["failures"] = 0
            _write_state(d, state)
        return priv


def set_crypto_erase(
    after: int, passphrase: str, confirmation: str, *, data_dir: Path | None = None
) -> None:
    """Schaltet Crypto-Erase ein (3..20) oder aus (0)."""
    if (
        isinstance(after, bool)
        or not isinstance(after, int)
        or not (after == 0 or ERASE_MIN <= after <= ERASE_MAX)
    ):
        raise DatalockError(
            f"Der Wert muss 0 (aus) oder zwischen {ERASE_MIN} und {ERASE_MAX} liegen."
        )
    if after and confirmation != ERASE_SENTENCE:
        raise DatalockError(
            f"Bestätigung falsch. Zum Einschalten genau eingeben: {ERASE_SENTENCE}"
        )
    pw = _check_pass(passphrase)
    d = _dir(data_dir)
    key = _read_key(d)
    _verify_passphrase(d, key, pw)
    with _state_lock(d):
        state = _read_state(d)
        state["crypto_erase_after"] = after
        state["failures"] = 0
        _write_state(d, state)


def _read_key(d: Path) -> dict:
    if is_erased(d):
        with contextlib.suppress(DatalockError):
            _erase_key(d, "")  # unterbrochene Vernichtung zu Ende bringen
        raise DatalockError(ERASED_MSG)
    try:
        data = json.loads((d / KEY_FILE).read_text(encoding="utf-8"))
        for k in ("public", "salt", "nonce", "wrapped"):
            base64.b64decode(data[k])
        return data
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise DatalockError(
            "Datentresor nicht eingerichtet (datalock-key.json fehlt oder defekt). "
            "Bitte zuerst 'jarvis datalock init' ausführen."
        ) from exc


def _derive(shared: bytes, eph_pub: bytes, vault_pub: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=eph_pub + vault_pub,
        info=_HKDF_INFO,
    ).derive(shared)


def _encrypt_file(src: Path, dst: Path, vault_pub: bytes, name: str) -> None:
    """Verschlüsselt ``src`` atomar nach ``dst`` (.enc); ``name`` ist die AAD."""
    eph = X25519PrivateKey.generate()
    eph_pub = eph.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    shared = eph.exchange(X25519PublicKey.from_public_bytes(vault_pub))
    key = _derive(shared, eph_pub, vault_pub)
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, src.read_bytes(), name.encode("utf-8"))
    _write_atomic(dst, MAGIC + eph_pub + nonce + ct)


def _shred(path: Path) -> None:
    """Überschreibt mit Nullen und löscht (auf SSD nicht verlässlich)."""
    try:
        size = path.stat().st_size
        with open(path, "r+b") as fh:
            fh.write(b"\x00" * size)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError:  # pragma: no cover - best effort
        pass
    path.unlink(missing_ok=True)


def _side(d: Path, rel: str, suffix: str) -> Path:
    return d / (rel + suffix)


def _stamp() -> str:
    return f"{time.strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(2)}"


def _put_back(d: Path, src: Path, rel: str) -> None:
    """``src`` wird wieder ``rel``; eine inzwischen neue Datei bleibt daneben."""
    target = d / rel
    if os.path.lexists(target):
        os.replace(target, d / konflikt_name(rel, _stamp()))
    os.replace(src, target)


def _recover(d: Path) -> dict[str, str]:
    """Räumt Reste eines Abbruchs auf; gibt nicht Aufgeräumtes zurück."""
    left: dict[str, str] = {}
    journal = d / UNLOCK_JOURNAL
    if journal.exists():
        try:
            try:
                names = list(json.loads(journal.read_text(encoding="utf-8"))["names"])
            except (ValueError, KeyError, TypeError):
                names = []  # defekt: die .enc sind noch da, unten aufräumen
            _finish_unlock(d, names)
        except OSError as exc:
            raise LockIncomplete(0, {UNLOCK_JOURNAL: exc.strerror or str(exc)}) from exc
    for e in list(scan(d)):
        try:
            if e.kind == "enc_tmp":
                e.path.unlink(missing_ok=True)
            elif e.kind == "rest":
                _shred(e.path)
            elif e.kind == "work":
                if _side(d, e.rel, ENC).exists():
                    _shred(e.path)
                else:
                    _put_back(d, e.path, e.rel)
        except OSError as exc:
            left[e.rel] = exc.strerror or str(exc)
    return left


def _finish_unlock(d: Path, names: list[str]) -> None:
    """Zweiter Teil von ``unlock``: umbenennen, ``.enc`` löschen, Protokoll weg."""
    known = {e.rel for e in scan(d) if e.kind in ("enc", "rest")}
    for rel in names:
        if rel not in known:  # schon erledigt (oder kein Tresor-Name)
            continue
        tmp, enc = _side(d, rel, UNLOCK_TMP), _side(d, rel, ENC)
        if tmp.exists():
            _put_back(d, tmp, rel)
        if (d / rel).exists():
            fsync_dir(enc.parent)
            enc.unlink(missing_ok=True)
    (d / UNLOCK_JOURNAL).unlink(missing_ok=True)


def _lock_group(
    d: Path, group: list[tuple[str, str]], vault_pub: bytes, busy: set
) -> None:
    """Sperrt zusammengehörige Dateien ganz oder gar nicht. (Name, Zielname)"""
    for rel, _ in group:
        st = (d / rel).stat()
        if (st.st_dev, st.st_ino) in busy:
            raise OSError("von einem laufenden Programm geöffnet")
    moved: list[tuple[str, str]] = []
    try:
        for rel, new in group:
            work = _side(d, new, WORK)
            if os.path.lexists(work) or _side(d, new, ENC).exists():
                raise OSError("Rest eines früheren Laufs ist noch belegt")
            os.replace(d / rel, work)
            moved.append((rel, new))
        for _, new in group:
            _encrypt_file(_side(d, new, WORK), _side(d, new, ENC), vault_pub, new)
    except (OSError, MemoryError, OverflowError):
        for rel, new in moved:  # .enc zuerst weg: .locking ohne .enc ist heilbar
            _side(d, new, ENC).unlink(missing_ok=True)
            _put_back(d, _side(d, new, WORK), rel)
        raise
    fsync_dir((d / group[0][0]).parent)
    for _, new in group:
        _shred(_side(d, new, WORK))


def _release_own_logs(d: Path) -> None:
    """Eigene Protokolldatei (``--verbose``: cli.log) schließen."""
    log = logging.getLogger("openjarvis")
    for h in list(log.handlers):
        if isinstance(h, logging.FileHandler) and d in Path(h.baseFilename).parents:
            log.removeHandler(h)
            h.close()


def _lock_all(d: Path) -> int:
    """Wie ``lock``, setzt die gehaltene ``vault_lock`` voraus."""
    key = _read_key(d)
    vault_pub = base64.b64decode(key["public"])
    if len(vault_pub) != 32 or (
        "public_sha256" in key
        and key["public_sha256"] != hashlib.sha256(vault_pub).hexdigest()
    ):
        raise DatalockError(
            "Der öffentliche Tresor-Schlüssel ist beschädigt. Es wurde nichts "
            "verschlüsselt; bitte datalock-key.json aus der Sicherung wiederherstellen."
        )
    _release_own_logs(d)
    remaining = _recover(d)
    groups: dict[str, list[str]] = {}
    encs: set[str] = set()
    for e in scan(d):
        if e.kind == "plain":
            groups.setdefault(family(e.rel), []).append(e.rel)
        elif e.kind == "enc":
            encs.add(e.rel)
    busy = open_inodes()
    stamp = _stamp()
    count = 0
    for name, rels in sorted(groups.items()):
        clash = any(r in encs for r in rels)
        group = [(r, konflikt_name(r, stamp) if clash else r) for r in rels]
        try:
            _lock_group(d, group, vault_pub, busy)
            count += len(rels)
        except (OSError, MemoryError, OverflowError) as exc:
            remaining[name] = getattr(exc, "strerror", None) or str(exc) or repr(exc)
    for e in _plaintext(d):  # Gegenprobe: nur der Blick auf die Platte zählt
        if e.rel not in remaining and family(e.rel) not in remaining:
            remaining[e.rel] = "während des Sperrens neu angelegt oder nicht lesbar"
    if remaining:
        raise LockIncomplete(count, remaining)
    return count


def lock(
    *, data_dir: Path | None = None, before: Callable[[], None] | None = None
) -> int:
    """Verschlüsselt alle Tresor-Dateien; braucht keine Passphrase.

    ``before`` läuft unter der Prozess-Sperre und kann per Ausnahme abbrechen
    (z. B. „Server läuft“). Bleibt Klartext übrig: ``LockIncomplete``.
    """
    d = _dir(data_dir)
    _read_key(d)
    with vault_lock(d):
        if before is not None:
            before()
        return _lock_all(d)


def _plaintext(d: Path) -> Iterator[Entry]:
    return (e for e in scan(d) if e.kind in ("plain", "work", "rest", "error"))


def plaintext_left(data_dir: Path | None = None) -> list[str]:
    """Namen aller Tresor-Dateien, die gerade (auch) im Klartext daliegen."""
    return sorted({e.rel for e in _plaintext(_dir(data_dir))})


def linked_targets(data_dir: Path | None = None) -> list[str]:
    """Verknüpfungen mit Tresor-Namen: Ihr Ziel wird NICHT verschlüsselt."""
    return [e.rel for e in scan(_dir(data_dir)) if e.kind == "link"]


def is_initialised(data_dir: Path | None = None) -> bool:
    """Ist der Datentresor eingerichtet (Schlüsseldatei vorhanden)?"""
    return (_dir(data_dir) / KEY_FILE).exists()


def is_locked(data_dir: Path | None = None) -> bool:
    """Startsperre: gibt es verschlüsselte oder halb bearbeitete Dateien?"""
    return any(e.kind in ("enc", "work") for e in scan(_dir(data_dir)))


def is_fully_locked(data_dir: Path | None = None) -> bool:
    """GESPERRT: verschlüsselte Dateien und kein Klartext mehr daneben."""
    return is_locked(data_dir) and not plaintext_left(data_dir)


def _decrypt(raw: bytes, name: str, priv: X25519PrivateKey, vault_pub: bytes) -> bytes:
    if len(raw) < _HEADER + 16 or not raw.startswith(MAGIC):
        raise DatalockError(f"{name}.enc: kein gültiges Tresor-Format.")
    eph_pub = raw[5:37]
    nonce = raw[37:49]
    try:
        shared = priv.exchange(X25519PublicKey.from_public_bytes(eph_pub))
        key = _derive(shared, eph_pub, vault_pub)
        return AESGCM(key).decrypt(nonce, raw[49:], name.encode("utf-8"))
    except (InvalidTag, ValueError) as exc:
        raise DatalockError(
            f"{name}.enc ist beschädigt oder verändert (Prüfung fehlgeschlagen)."
        ) from exc


HOST_MSG = (
    "Dieses System läuft auf anderer Hardware als zuvor. "
    "Zum Entsperren wird zusätzlich der 2FA-Code benötigt."
)


def host_state(data_dir: Path | None = None, *, fingerprint: str | None = None) -> str:
    """'gebunden', 'anderer Host' oder 'ungebunden' (alte Schlüsseldatei)."""
    stored = _read_key(_dir(data_dir)).get("host_fp")
    if not isinstance(stored, str) or not stored:
        return "ungebunden"
    fp = hostbind.host_fingerprint() if fingerprint is None else fingerprint
    return "gebunden" if stored == fp else "anderer Host"


def bound_totp(data_dir: Path | None = None) -> str:
    """Kennung der 2FA-Einrichtung, an die der Tresor gebunden ist ('' = keine)."""
    return str(_read_key(_dir(data_dir)).get("totp_sha256") or "")


def needs_host_code(
    data_dir: Path | None = None, *, fingerprint: str | None = None
) -> bool:
    """Braucht ``unlock`` auf diesem Rechner zusätzlich den 2FA-Code?"""
    return host_state(data_dir, fingerprint=fingerprint) == "anderer Host"


TOTP_MISMATCH_MSG = (
    "Die 2FA-Einrichtung gehört nicht zu diesem Tresor. Mit der ursprünglichen "
    "Konfiguration (restricted-tools-2fa.json) erneut versuchen."
)


def _operator_secret_hash() -> str | None:
    """SHA-256 des bestätigten Betreiber-2FA-Geheimnisses, sonst None."""
    from openjarvis.core.paths import get_config_dir
    from openjarvis.security import totp as _totp

    st = _totp.read_state(get_config_dir() / "restricted-tools-2fa.json")
    if not st.get("secret") or not st.get("confirmed"):
        return None
    return hashlib.sha256(str(st["secret"]).encode("utf-8")).hexdigest()


def _verify_operator_code(code: str | None) -> Callable[[], None]:
    from openjarvis.core.paths import get_config_dir
    from openjarvis.security import totp as _totp

    if not code or not str(code).strip():
        raise DatalockError(HOST_MSG)
    plain = str(code).strip().replace(" ", "")
    state_file = get_config_dir() / "restricted-tools-2fa.json"
    try:
        if len(plain) == 6 and plain.isascii() and plain.isdigit():
            return _totp.verify(
                state_file,
                plain,
                setup_hint="Zuerst 'jarvis restricted-tools setup'.",
            )
        else:  # Wiederherstellungscode (verbraucht, Fehlversuche zählen zur Sperre)
            return _totp.use_recovery_code(state_file, str(code))
    except _totp.TotpError as exc:
        raise DatalockError(str(exc)) from exc


def unlock(
    passphrase: str,
    *,
    data_dir: Path | None = None,
    code: str | None = None,
    fingerprint: str | None = None,
) -> int:
    """Entschlüsselt alle ``*.enc``; prüft alles, bevor eine Datei ersetzt wird.

    Reihenfolge: Passphrase (ohne Dateiänderung) → Host/2FA → Entschlüsseln.
    ``fingerprint`` ist nur für Tests gedacht.
    """
    pw = _check_pass(passphrase)
    d = _dir(data_dir)
    _read_key(d)
    with vault_lock(d):
        return _unlock_all(d, pw, code, fingerprint)


def _unlock_all(d: Path, pw: bytes, code: str | None, fingerprint: str | None) -> int:
    key = _read_key(d)
    vault_pub = base64.b64decode(key["public"])
    priv = _verify_passphrase(d, key, pw)
    fp = hostbind.host_fingerprint() if fingerprint is None else fingerprint
    stored = key.get("host_fp") if isinstance(key.get("host_fp"), str) else ""
    moved = bool(stored) and stored != fp
    undo_code: Callable[[], None] | None = None
    if moved:
        bound = key.get("totp_sha256")
        if isinstance(bound, str) and bound:
            if _operator_secret_hash() != bound:
                raise DatalockError(TOTP_MISMATCH_MSG)
        undo_code = _verify_operator_code(code)
    try:
        return _unlock_checked(d, key, priv, vault_pub, fp, stored, moved)
    except BaseException:
        if undo_code:  # Entsperren gescheitert: den 2FA-Code nicht verbrauchen
            with contextlib.suppress(Exception):
                undo_code()
        raise


def _unlock_checked(
    d: Path,
    key: dict,
    priv: X25519PrivateKey,
    vault_pub: bytes,
    fp: str,
    stored: str,
    moved: bool,
) -> int:
    try:
        left = _recover(d)
    except LockIncomplete as exc:
        left = exc.remaining
    if left:
        raise DatalockError(
            f"Reste eines früheren Laufs sind noch belegt: {', '.join(sorted(left))}. "
            "Bitte das Programm beenden, das sie benutzt, und erneut entsperren."
        )
    names = _decrypt_all(d, priv, vault_pub)
    if names:
        try:
            _finish_unlock(d, names)
        except OSError as exc:
            raise DatalockError(
                f"Entsperren unterbrochen ({exc}). Es ist nichts verloren; bitte "
                "'jarvis datalock unlock' erneut ausführen."
            ) from exc
    changed = stored != fp  # Umzug (nach 2FA) oder erste Bindung einer alten Datei
    if changed:
        key["host_fp"] = fp
    # Auf demselben Rechner auch ein neu eingerichtetes 2FA übernehmen. Das
    # schwächt nichts: Wer hier entsperren kann, hat die Daten bereits. Nach
    # einem Umzug (moved) stimmt der Wert schon, sonst wären wir nicht hier.
    h = _operator_secret_hash()
    if h and key.get("totp_sha256") != h:
        key["totp_sha256"] = h
        changed = True
    if changed:
        key["version"] = max(int(key.get("version", 1)), 2)
        _write_atomic(d / KEY_FILE, json.dumps(key).encode("utf-8"))
        if moved:
            from openjarvis.core.paths import get_config_dir

            try:
                hostbind.write_log(get_config_dir(), stored, fp)
            except OSError:  # pragma: no cover - Protokoll darf Entsperren nicht kippen
                pass
    return len(names)


def _decrypt_all(d: Path, priv: X25519PrivateKey, vault_pub: bytes) -> list[str]:
    """Erster Teil von ``unlock``: alles prüfen, nur Zwischendateien schreiben."""
    names: list[str] = []
    try:
        for e in [e for e in scan(d) if e.kind == "enc"]:
            data = _decrypt(e.path.read_bytes(), e.rel, priv, vault_pub)
            target = d / e.rel
            names.append(e.rel)
            if target.exists():
                if target.read_bytes() != data:
                    raise DatalockError(
                        f"{e.rel} existiert bereits mit anderem Inhalt (ein Programm "
                        "hat die Datei im gesperrten Zustand neu angelegt). Nichts "
                        "wurde verändert, es ist nichts verloren.\n"
                        "Ausweg: zuerst 'jarvis datalock lock', dann erneut "
                        "'jarvis datalock unlock'. Beide Fassungen bleiben "
                        "erhalten, die neu angelegte mit '.konflikt-' im Namen."
                    )
                continue
            _write_sync(_side(d, e.rel, UNLOCK_TMP), data)
        if names:
            _write_atomic(
                d / UNLOCK_JOURNAL, json.dumps({"names": names}).encode("utf-8")
            )
    except BaseException as exc:
        if not (d / UNLOCK_JOURNAL).exists():
            for rel in names:
                with contextlib.suppress(OSError):
                    if _side(d, rel, UNLOCK_TMP).exists():
                        _shred(_side(d, rel, UNLOCK_TMP))
        if isinstance(exc, (OSError, MemoryError)):
            raise DatalockError(
                f"Entsperren abgebrochen, nichts wurde verändert: {exc}"
            ) from exc
        raise
    return names


def konflikt_copies(data_dir: Path | None = None) -> list[str]:
    """Konfliktkopien, die nach einem ``unlock`` von Hand zu prüfen sind."""
    found = (e.rel for e in scan(_dir(data_dir)) if e.kind == "plain")
    return [r for r in found if ".konflikt-" in r]


GATE_MSG = (
    "Der Datentresor ist gesperrt. Dieser Befehl braucht die entsperrten Daten.\n"
    "Bitte zuerst entsperren:  jarvis datalock unlock"
)


def check_startup_gate(data_dir: Path | None = None, *, unclean: bool = False) -> None:
    """Verweigert den Serverstart bei gesperrtem Tresor; sperrt bei Verdacht.

    Liegt der Klartext offen, obwohl der letzte Server nicht sauber endete
    (``unclean``) oder die Box auf anderer Hardware läuft, wird erst gesperrt
    und dann ebenfalls verweigert. Setzt die gehaltene ``vault_lock`` voraus.
    """
    import sys

    d = _dir(data_dir)
    if is_locked(d):
        if plaintext_left(d):  # Teilsperre: Klartext neben verschlüsselten Dateien
            print(
                "Der Datentresor ist nur teilweise gesperrt. Die Box startet nicht, "
                "solange Klartext neben verschlüsselten Dateien liegt.\n"
                "Bitte vervollständigen:  jarvis datalock lock",
                file=sys.stderr,
            )
            raise SystemExit(1)
        print(
            "Der Datentresor ist gesperrt. Die Box startet nicht, solange die "
            "Datenbanken verschlüsselt sind.\n"
            "Bitte zuerst entsperren:  jarvis datalock unlock",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if not is_initialised(d):
        return
    reason = "Die Prüfung des Datentresors ist fehlgeschlagen."
    try:
        if unclean:
            reason = (
                "Der Server wurde zuletzt nicht sauber beendet (Stromausfall, "
                "Absturz oder erzwungenes Ende)."
            )
        elif host_state(d) == "anderer Host":
            reason = "Diese Box läuft auf anderer Hardware als zuvor."
        else:
            return
        _lock_all(d)
        if not is_locked(d):
            return  # noch keine Daten vorhanden, nichts zu schützen
        rest = "Die Daten wurden vorsorglich gesperrt."
    except DatalockError as exc:
        rest = str(exc)
    print(
        f"{reason} {rest}\nDer Server startet nicht. "
        "Bitte zuerst entsperren:  jarvis datalock unlock",
        file=sys.stderr,
    )
    raise SystemExit(1)
