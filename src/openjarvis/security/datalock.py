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
HKDF-SHA256; der Dateiname ist als Zusatzdaten (AAD) gebunden.

Abbruchsicherheit (Stromausfall): Je Datei wird erst ``<name>.enc.tmp``
geschrieben und per fsync gesichert, dann per ``replace`` aktiviert. Erst danach
wird der Klartext per Umbenennung in ``<name>.shred`` abgesetzt, mit Nullen
überschrieben und gelöscht. Regeln beim erneuten Lauf:

* Klartext UND ``.enc`` vorhanden: die vorhandene ``.enc`` wird NIE ersetzt
  (sie könnte die einzige Kopie echter Daten sein, der Klartext z. B. eine
  frisch angelegte leere Datenbank). Der Klartext wird stattdessen als
  ``<stamm>.konflikt-<zeit><endung>.enc`` zusätzlich abgelegt; ``unlock``
  stellt beide Dateien wieder her.
* ``<name>.tmp`` (Klartext-Rest eines abgebrochenen ``unlock``) wird vernichtet.
* ``.enc.tmp`` ist immer unvollständig und wird verworfen.
* ``.shred`` ist nur Rest eines Überschreibens und wird vernichtet.

Host-Bindung (Ebene 5): ``init`` speichert den Fingerabdruck des Rechners
(``host_fp``). Weicht er beim ``unlock`` ab, ist zusätzlich ein gültiger
Betreiber-2FA-Code nötig; danach wird neu gebunden und in ``hostbind.log``
protokolliert. Das ist eine Richtlinienprüfung neben den Daten, KEINE
kryptografische Bindung: Wer Plattenabbild und Passphrase hat, kann die
Schlüsseldatei ändern (siehe ``hostbind``). Alte Schlüsseldateien ohne
``host_fp`` werden beim ersten erfolgreichen ``unlock`` gebunden.

Zusätzlich steht ``totp_sha256`` (SHA-256 des Betreiber-2FA-Geheimnisses) in der
Schlüsseldatei, sobald 2FA bestätigt ist (bei ``init``, sonst beim nächsten
erfolgreichen ``unlock``). Auf einem neuen Rechner muss das 2FA-Geheimnis in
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
  zählt dort nur dann als Fehlversuch, wenn Crypto-Erase bereits scharf ist). Wer ``datalock-state.json`` löscht, setzt
  den Zähler zurück, braucht dazu aber Dateizugriff (Ebene 1 schützt).
* Zähler, Prüfung und Löschen laufen unter einer prozessübergreifenden Sperre
  (``datalock-state.lock``, O_EXCL, veraltet nach 10 s): parallele Versuche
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
import os
import secrets
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from openjarvis.security import hostbind

MAGIC = b"OJLK1"
KEY_FILE = "datalock-key.json"
STATE_FILE = "datalock-state.json"
ERASE_LOG = "datalock-erase.log"
ERASE_SENTENCE = "ICH WEISS, DASS DIE DATEN DANN VERLOREN SIND"
ERASE_MIN, ERASE_MAX = 3, 20
SUFFIXES = (".db", ".db-wal", ".db-shm")
_HKDF_INFO = b"inselhort-datalock-v1"
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
_HEADER = len(MAGIC) + 32 + 12


class DatalockError(RuntimeError):
    """Datentresor-Aktion fehlgeschlagen."""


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


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":  # Schlüssel-/Zustandsdatei: parallele Schreiber
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    else:
        tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    try:
        os.chmod(tmp, 0o600)
    except OSError:  # pragma: no cover - Windows
        pass
    tmp.replace(path)


def _is_target(name: str) -> bool:
    return name.endswith(SUFFIXES)


def _is_enc(name: str) -> bool:
    return name.endswith(".enc") and _is_target(name[: -len(".enc")])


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
    old_enc = d.is_dir() and any(_is_enc(p.name) for p in d.iterdir() if p.is_file())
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


def _read_state_strict(d: Path) -> dict:
    """Wie ``_read_state``, aber ohne stilles Scheitern bei Lesefehlern.

    Fehlt die Datei: {} (noch kein Zustand). Defektes JSON: {} (bewusst
    akzeptiert, siehe Bericht). Anderer OSError (z. B. Virenscanner hält die
    Datei): 5 Versuche à 50 ms, dann DatalockError, damit ein Lesefehler nie
    als „Crypto-Erase aus“ gilt.
    """
    for attempt in range(5):
        try:
            data = json.loads(_state_path(d).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except ValueError:
            return {}
        except OSError:
            if attempt < 4:
                time.sleep(0.05)
    if (d / KEY_FILE).exists():
        raise DatalockError(STATE_UNREADABLE_MSG)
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
    """Vernichtet den Schlüssel (idempotent). Marke zuerst, dann Nullen, dann löschen."""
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
    if isinstance(after, bool) or not isinstance(after, int) or not (
        after == 0 or ERASE_MIN <= after <= ERASE_MAX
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


def _encrypt_file(src: Path, dst: Path, vault_pub: bytes) -> None:
    """Verschlüsselt ``src`` atomar nach ``dst`` (.enc)."""
    eph = X25519PrivateKey.generate()
    eph_pub = eph.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    shared = eph.exchange(X25519PublicKey.from_public_bytes(vault_pub))
    key = _derive(shared, eph_pub, vault_pub)
    nonce = secrets.token_bytes(12)
    ct = AESGCM(key).encrypt(nonce, src.read_bytes(), src.name.encode("utf-8"))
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


def lock(*, data_dir: Path | None = None) -> int:
    """Verschlüsselt alle Datenbankdateien; braucht keine Passphrase."""
    d = _dir(data_dir)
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
    # Reste früherer Abbrüche
    for p in d.iterdir():
        if p.is_file() and p.name.endswith(".enc.tmp"):
            p.unlink(missing_ok=True)
        elif p.is_file() and (
            p.name.endswith(".shred")
            or (p.name.endswith(".tmp") and _is_target(p.name[: -len(".tmp")]))
        ):
            _shred(p)
    count = 0
    for p in sorted(d.iterdir()):
        if not (p.is_file() and _is_target(p.name)):
            continue
        enc = d / (p.name + ".enc")
        if enc.exists():
            stamp = time.strftime("%Y%m%dT%H%M%S")
            suffix = next(x for x in SUFFIXES if p.name.endswith(x))
            stem = p.name[: -len(suffix)]
            i = 0
            while True:
                alt = f"{stem}.konflikt-{stamp}{'' if i == 0 else f'-{i}'}{suffix}"
                if not (d / alt).exists() and not (d / (alt + ".enc")).exists():
                    break
                i += 1
            alt_path = d / alt
            p.replace(alt_path)
            p = alt_path
            enc = d / (alt + ".enc")
        _encrypt_file(p, enc, vault_pub)
        shred = p.with_name(p.name + ".shred")
        p.replace(shred)
        _shred(shred)
        count += 1
    return count


def is_initialised(data_dir: Path | None = None) -> bool:
    """Ist der Datentresor eingerichtet (Schlüsseldatei vorhanden)?"""
    return (_dir(data_dir) / KEY_FILE).exists()


def is_locked(data_dir: Path | None = None) -> bool:
    d = _dir(data_dir)
    return d.is_dir() and any(_is_enc(p.name) for p in d.iterdir() if p.is_file())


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


def host_state(
    data_dir: Path | None = None, *, fingerprint: str | None = None
) -> str:
    """'gebunden', 'anderer Host' oder 'ungebunden' (alte Schlüsseldatei)."""
    stored = _read_key(_dir(data_dir)).get("host_fp")
    if not isinstance(stored, str) or not stored:
        return "ungebunden"
    fp = hostbind.host_fingerprint() if fingerprint is None else fingerprint
    return "gebunden" if stored == fp else "anderer Host"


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


def _verify_operator_code(code: str | None) -> None:
    from openjarvis.core.paths import get_config_dir
    from openjarvis.security import totp as _totp

    if not code or not str(code).strip():
        raise DatalockError(HOST_MSG)
    plain = str(code).strip().replace(" ", "")
    state_file = get_config_dir() / "restricted-tools-2fa.json"
    try:
        if len(plain) == 6 and plain.isascii() and plain.isdigit():
            _totp.verify(
                state_file,
                plain,
                setup_hint="Zuerst 'jarvis restricted-tools setup'.",
            )
        else:  # Wiederherstellungscode (verbraucht, Fehlversuche zählen zur Sperre)
            _totp.use_recovery_code(state_file, str(code))
    except _totp.TotpError as exc:
        raise DatalockError(str(exc)) from exc


def unlock(
    passphrase: str,
    *,
    data_dir: Path | None = None,
    code: str | None = None,
    fingerprint: str | None = None,
) -> int:
    """Entschlüsselt alle ``*.enc``; prüft vorher alles, bevor Dateien entstehen.

    Reihenfolge: Passphrase (ohne Dateiänderung) → Host/2FA → Entschlüsseln.
    ``fingerprint`` ist nur für Tests gedacht.
    """
    pw = _check_pass(passphrase)
    d = _dir(data_dir)
    key = _read_key(d)
    vault_pub = base64.b64decode(key["public"])
    priv = _verify_passphrase(d, key, pw)
    fp = hostbind.host_fingerprint() if fingerprint is None else fingerprint
    stored = key.get("host_fp") if isinstance(key.get("host_fp"), str) else ""
    moved = bool(stored) and stored != fp
    if moved:
        bound_totp = key.get("totp_sha256")
        if isinstance(bound_totp, str) and bound_totp:
            if _operator_secret_hash() != bound_totp:
                raise DatalockError(TOTP_MISMATCH_MSG)
        _verify_operator_code(code)
    encs = sorted(p for p in d.iterdir() if p.is_file() and _is_enc(p.name))
    # Vorprüfung: alles entschlüsseln, Konflikte erkennen, noch nichts schreiben.
    plain: list[tuple[Path, Path, bytes]] = []
    for e in encs:
        name = e.name[: -len(".enc")]
        data = _decrypt(e.read_bytes(), name, priv, vault_pub)
        target = d / name
        if target.exists() and target.read_bytes() != data:
            raise DatalockError(
                f"{name} existiert bereits mit anderem Inhalt. "
                "Nichts wurde verändert; bitte manuell klären."
            )
        plain.append((e, target, data))
    for stale in list(d.iterdir()):
        if stale.is_file() and stale.name.endswith(".tmp") and _is_target(
            stale.name[: -len(".tmp")]
        ):
            _shred(stale)
    for e, target, data in plain:
        if not target.exists():
            _write_atomic(target, data)
        e.unlink()
    changed = stored != fp  # Umzug (nach 2FA) oder erste Bindung einer alten Datei
    if changed:
        key["host_fp"] = fp
    if not key.get("totp_sha256"):
        h = _operator_secret_hash()
        if h:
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
    return len(plain)


def check_startup_gate(data_dir: Path | None = None) -> None:
    """Verweigert den Serverstart, solange der Datentresor gesperrt ist."""
    if is_locked(data_dir):
        import sys

        print(
            "Der Datentresor ist gesperrt. Die Box startet nicht, solange die "
            "Datenbanken verschlüsselt sind.\n"
            "Bitte zuerst entsperren:  jarvis datalock unlock",
            file=sys.stderr,
        )
        raise SystemExit(1)
