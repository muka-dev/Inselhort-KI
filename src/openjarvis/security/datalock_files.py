"""Datentresor: welche Dateien dazugehören, und die Sperre zwischen Prozessen.

Die Liste folgt dem, was der Code im Konfigurationsordner tatsächlich ablegt:

* Datenbanken (``*.db``, ``*.sqlite``, ``*.sqlite3`` samt ``-wal``/``-shm``/
  ``-journal``) in allen Unterordnern, außer in Programmordnern (``SKIP_DIRS``).
* Einzelne Dateien der obersten Ebene (``ROOT_FILES``): Merkdateien, Fakten,
  Zugangsdaten, Protokolle mit Gesprächsinhalt.
* Ganze Ordner (``ROOT_DIRS``): Zugangsdaten der Datenquellen, Anhänge,
  Vektorspeicher, Audio-Briefings, Lernsitzungen, Personas, MCP-Server.

Bewusst draußen bleibt alles, was VOR dem Entsperren gebraucht wird:
``config.toml``, ``datalock-*``, ``restricted-tools*.json``, ``totp-*.json``,
``accounts.json``, ``egress*``, ``hostbind.log``, ``server-running.json``,
``server.json``/``server.pid`` und Sperrdateien.

Verknüpfungen (Symlinks, Windows-Junctions) werden nie verfolgt.
"""

from __future__ import annotations

import contextlib
import os
import re
import stat
import sys
import time
from pathlib import Path
from typing import Iterator, NamedTuple

MAGIC = b"OJLK1"
ENC = ".enc"
ENC_TMP = ".enc.tmp"
WORK = ".locking"  # beanspruchter Klartext während ``lock``
UNLOCK_TMP = ".entsperrt.tmp"
LOCK_NAME = "datalock-vault.lock"

_DB = re.compile(r"^(?P<main>.*\.(?:db|sqlite3?))(?:-wal|-shm|-journal)?$", re.I)
_KONFLIKT = re.compile(r"\.konflikt-\d{8}T\d{6}(?:-[0-9a-f]+)?")
ROOT_FILES = (
    "memory.md",
    "user.md",
    "soul.md",
    "memory_facts.jsonl",
    "credentials.toml",
    "cloud-keys.env",
    ".vault_key",
    "folders.json",
    "memory_backend.json",
    "server.log",
    "cli.log",
)
ROOT_DIRS = (
    "blobs",
    "connectors",
    "digests",
    "embeddings",
    "lancedb",
    "learning",
    "logs",
    "mcp",
    "personas",
    "qdrant",
    "traces",
    "whatsapp_auth",
    "whatsapp_baileys_bridge/auth",
)
SKIP_DIRS = frozenset(
    {".git", ".scripts", ".venv", "__pycache__", "cache", "node_modules"}
    | {"skill-cache", "src", "venv"}
)


class Entry(NamedTuple):
    rel: str  # Zielname relativ zum Ordner (ohne .enc/.locking usw.), mit "/"
    path: Path
    kind: str  # plain | enc | enc_tmp | work | rest | link | error


def _in_root_dir(rel: str) -> bool:
    low = rel.lower() + "/"
    return any(low.startswith(d + "/") for d in ROOT_DIRS)


def _is_db(rel: str) -> bool:
    return bool(_DB.match(_KONFLIKT.sub("", rel.rsplit("/", 1)[-1])))


def is_target(rel: str) -> bool:
    """Gehört dieser Klartextname (relativ, mit ``/``) in den Tresor?"""
    if _is_db(rel) or _in_root_dir(rel):
        return True
    name = _KONFLIKT.sub("", rel).lower()
    return "/" not in rel and any(
        name == f or name.startswith(f + ".") for f in ROOT_FILES
    )


def family(rel: str) -> str:
    """Datenbank und Begleitdateien gehören zusammen: Name der Hauptdatei."""
    m = _DB.match(rel)
    return m["main"] if m else rel


def konflikt_name(rel: str, stamp: str) -> str:
    """``a.db-wal`` → ``a.konflikt-<stamp>.db-wal`` (bleibt ein Tresor-Ziel)."""
    head, sep, name = rel.rpartition("/")
    m = re.match(r"^(.*?)(\.(?:db|sqlite3?)(?:-wal|-shm|-journal)?)$", name, re.I)
    stem, suffix = m.groups() if m else os.path.splitext(name)
    return f"{head}{sep}{stem}.konflikt-{stamp}{suffix}"


def _has_magic(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(len(MAGIC)) == MAGIC
    except OSError:
        return True  # nicht lesbar: vorsichtshalber als Tresordatei behandeln


def _classify(rel: str, path: Path) -> tuple[str, str] | None:
    for suffix, kind in ((ENC_TMP, "enc_tmp"), (WORK, "work"), (UNLOCK_TMP, "rest")):
        if rel.endswith(suffix) and is_target(rel[: -len(suffix)]):
            return rel[: -len(suffix)], kind
    for suffix in (".shred", ".tmp"):  # Reste älterer Fassungen (nur Datenbanken)
        if rel.endswith(suffix) and _is_db(rel[: -len(suffix)]):
            return rel[: -len(suffix)], "rest"
    if rel.endswith(ENC):
        base = rel[: -len(ENC)]
        # In ganzen Ordnern kann eine fremde Datei auf .enc enden.
        if is_target(base) and (not _in_root_dir(base) or _has_magic(path)):
            return base, "enc"
    return (rel, "plain") if is_target(rel) else None


def _is_link(entry: os.DirEntry) -> bool:
    if entry.is_symlink():
        return True
    if sys.platform != "win32":
        return False
    tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
    # Die Konstante fehlt außerhalb von Windows (Tests simulieren win32).
    return tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def scan(d: Path, _prefix: str = "") -> Iterator[Entry]:
    """Alle Tresor-Dateien unter ``d``; Unlesbares kommt als ``error``."""
    try:
        with os.scandir(d) as it:
            entries = sorted(it, key=lambda e: e.name)
    except FileNotFoundError:
        return
    except OSError:
        yield Entry(_prefix, d, "error")
        return
    for e in entries:
        rel = _prefix + e.name
        path = Path(e.path)
        try:
            if _is_link(e):
                if is_target(rel):
                    yield Entry(rel, path, "link")
            elif e.is_dir():
                if _in_root_dir(rel) or e.name.lower() not in SKIP_DIRS:
                    yield from scan(path, rel + "/")
            elif e.is_file():
                found = _classify(rel, path)
                if found:
                    yield Entry(found[0], path, found[1])
        except FileNotFoundError:  # zwischen Auflisten und Ansehen verschwunden
            continue
        except OSError:
            yield Entry(rel, path, "error")


@contextlib.contextmanager
def vault_lock(d: Path, wait: float = 60.0):
    """Eine Sperre für ``lock``/``unlock``/Serverstart über Prozesse hinweg.

    Betriebssystem-Sperre: Sie fällt beim Absturz des Halters von selbst weg und
    kann nicht veralten. Reihenfolge gegen Verklemmung: immer zuerst diese,
    danach (kurz) ``datalock-state.lock``, nie umgekehrt. Nicht verschachteln.
    """
    from openjarvis.security.datalock import DatalockError

    try:
        d.mkdir(parents=True, exist_ok=True)
        fh = open(d / LOCK_NAME, "a+b")
    except OSError as exc:
        raise DatalockError(
            f"Das Datenverzeichnis {d} ist nicht beschreibbar "
            f"({exc.strerror or exc}). Bitte Rechte prüfen."
        ) from exc
    with fh:
        deadline = time.monotonic() + wait
        while not _try_lock(fh):
            if time.monotonic() >= deadline:
                raise DatalockError(
                    "Der Tresor wird gerade von einem anderen Vorgang gesperrt oder "
                    "entsperrt. Bitte kurz warten und erneut versuchen."
                )
            time.sleep(0.1)
        try:
            yield
        finally:
            _unlock(fh)


if os.name == "nt":
    import msvcrt

    def _try_lock(fh) -> bool:  # noqa: ANN001
        fh.seek(0)
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            return False

    def _unlock(fh) -> None:  # noqa: ANN001
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(fh) -> bool:  # noqa: ANN001
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def _unlock(fh) -> None:  # noqa: ANN001
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def open_inodes(proc: Path = Path("/proc")) -> set[tuple[int, int]]:
    """Linux: (Gerät, Inode) aller offenen Dateien der lesbaren Prozesse.

    Dort lässt sich eine offene Datei umbenennen und überschreiben; spätere
    Schreibzugriffe des anderen Programms gingen verloren. Unter Windows
    verweigert das System das Umbenennen selbst. macOS: keine Prüfung.
    """
    found: set[tuple[int, int]] = set()
    if not sys.platform.startswith("linux"):
        return found
    for fd in proc.glob("[0-9]*/fd/*"):
        with contextlib.suppress(OSError):
            st = os.stat(fd)
            if stat.S_ISREG(st.st_mode):
                found.add((st.st_dev, st.st_ino))
    return found


def fsync_dir(d: Path) -> None:
    """Umbenennungen dauerhaft machen (unter Windows nicht möglich)."""
    if os.name == "nt":
        return
    with contextlib.suppress(OSError):
        fd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
