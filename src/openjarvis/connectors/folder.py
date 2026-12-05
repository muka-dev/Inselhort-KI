"""Ordner-Connector: lokale Ordner, Netzlaufwerke und SMB-Freigaben.

Liest ausschließlich lesend Dateien unter einem Wurzelpfad (lokal, gemapptes
Laufwerk oder UNC-Pfad wie ``\\\\server\\share``) und liefert sie als
:class:`Document`. Der Betriebssystem-Mount übernimmt das Netzwerk; der
Connector selbst baut keine Verbindung auf.

Sicherheit:
- nur lesend, keine Symlink-Verfolgung, Dateien müssen unter der Wurzel liegen
- optionale Allowlist ``INSELHORT_FOLDER_ROOTS`` (durch ``os.pathsep`` getrennt):
  ist sie gesetzt, werden nur Pfade darunter akzeptiert
- Dateitypfilter und Größenlimit
- inkrementell über ``since`` (mtime); stabile ``doc_id`` je Relativpfad
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional
from xml.etree import ElementTree

from openjarvis.connectors import datev
from openjarvis.connectors._stubs import BaseConnector, Document, SyncStatus
from openjarvis.core.config import DEFAULT_CONFIG_DIR
from openjarvis.core.registry import ConnectorRegistry
from openjarvis.tools._stubs import ToolSpec

logger = logging.getLogger(__name__)

ROOTS_ENV = "INSELHORT_FOLDER_ROOTS"
MAX_FILE_BYTES = 50 * 1024 * 1024

_SKIP_DIRS = {".git", ".trash", "__pycache__", "node_modules", ".venv", "$RECYCLE.BIN"}
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _read_docx(path: Path) -> str:
    """Absätze aus word/document.xml (ohne Zusatzabhängigkeit)."""
    with zipfile.ZipFile(path) as zf:
        root = ElementTree.fromstring(zf.read("word/document.xml"))
    paras = []
    for p in root.iter(f"{_W_NS}p"):
        text = "".join(t.text or "" for t in p.iter(f"{_W_NS}t"))
        if text.strip():
            paras.append(text)
    return "\n\n".join(paras)


OCR_ENV = "INSELHORT_OCR"  # "0" schaltet OCR ab
OCR_LANG_ENV = "INSELHORT_OCR_LANG"  # Standard: deu
OCR_MAX_PAGES = 200
_MIN_TEXT_CHARS = 20  # weniger Text je Seite = Scan, OCR nötig


def _ocr_available() -> bool:
    return os.environ.get(OCR_ENV, "1") != "0" and shutil.which("tesseract") is not None


def _ocr_page(page: object) -> str:
    """Seite lokal rendern und mit Tesseract lesen (kein Netzwerk)."""
    lang = os.environ.get(OCR_LANG_ENV, "deu")
    with tempfile.TemporaryDirectory() as tmp:
        img = Path(tmp) / "p.png"
        page.to_image(resolution=200).save(str(img))  # type: ignore[attr-defined]
        res = subprocess.run(
            ["tesseract", str(img), "stdout", "-l", lang],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    return res.stdout if res.returncode == 0 else ""


def _read_pdf(path: Path) -> str:
    try:
        import pdfplumber  # type: ignore[import-untyped]
    except ImportError as exc:  # pragma: no cover - depends on env
        raise RuntimeError("PDF benötigt pdfplumber (pip install pdfplumber)") from exc
    ocr = _ocr_available()
    parts: List[str] = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages):
            text = page.extract_text() or ""
            if ocr and len(text.strip()) < _MIN_TEXT_CHARS and i < OCR_MAX_PAGES:
                text = _ocr_page(page) or text
            parts.append(text)
    return "\n\n".join(parts)


_EXTRACTORS: Dict[str, Callable[[Path], str]] = {
    ".txt": _read_text,
    ".md": _read_text,
    ".markdown": _read_text,
    ".csv": _read_text,
    ".docx": _read_docx,
    ".pdf": _read_pdf,
}
DEFAULT_EXTENSIONS = tuple(_EXTRACTORS)


def allowed_roots() -> List[Path]:
    raw = os.environ.get(ROOTS_ENV, "")
    return [Path(p) for p in raw.split(os.pathsep) if p.strip()]


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


@ConnectorRegistry.register("folder")
class FolderConnector(BaseConnector):
    """Read-only Ordner-/Netzlaufwerk-Quelle."""

    connector_id = "folder"
    display_name = "Ordner / Netzlaufwerk"
    auth_type = "filesystem"
    count_unit = "docs"  # Kachel zeigt Dateien statt Chunks

    def __init__(
        self,
        vault_path: str = "",
        extensions: Optional[List[str]] = None,
    ) -> None:
        # ``vault_path`` heißt wie bei Obsidian, damit Router/CLI unverändert passen.
        self._vault_path = vault_path
        exts = extensions if extensions is not None else list(DEFAULT_EXTENSIONS)
        self._extensions = {
            e.lower() if e.startswith(".") else f".{e.lower()}" for e in exts
        }
        self._connected = False
        self._items_synced = 0
        self._items_total = 0
        self._last_doc_ids: Optional[set] = None

    def current_doc_ids(self) -> Optional[set]:
        """Alle aktuell vorhandenen doc_ids (None, wenn nicht verlässlich)."""
        return self._last_doc_ids

    def _path_allowed(self) -> bool:
        roots = allowed_roots()
        return not roots or any(_is_under(Path(self._vault_path), r) for r in roots)

    strict = False  # True: nicht erreichbarer Pfad ist ein Sync-Fehler

    def _path_ok(self) -> bool:
        return (
            bool(self._vault_path)
            and Path(self._vault_path).is_dir()
            and self._path_allowed()
        )

    def is_connected(self) -> bool:
        return self._path_ok()

    def disconnect(self) -> None:
        self._vault_path = ""
        self._connected = False

    def sync(
        self,
        *,
        since: Optional[datetime] = None,
        cursor: Optional[str] = None,  # noqa: ARG002
    ) -> Iterator[Document]:
        self._last_doc_ids = None
        if not self._path_ok():
            if self.strict:
                raise OSError(
                    "Ordner nicht erreichbar oder nicht freigegeben: "
                    f"{self._vault_path}"
                )
            return
        root = Path(self._vault_path)
        candidates: List[Path] = []
        walk_errors: List[OSError] = []
        indexes: List[Path] = []
        for cur, dirs, files in os.walk(
            root, followlinks=False, onerror=walk_errors.append
        ):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
            for name in files:
                p = Path(cur) / name
                if p.is_symlink():
                    continue
                if p.suffix.lower() in self._extensions:
                    candidates.append(p)
                elif name.lower() == "index.xml":
                    indexes.append(p)
        # GoBD-Exporte: index.xml beschreibt die Tabellendateien im selben Ordner.
        gobd: Dict[Path, tuple] = {}
        for idx in indexes:
            for tname, tpath, opts in datev.gobd_tables(idx):
                if tpath.is_file() and not tpath.is_symlink():
                    gobd[tpath] = (tname, opts)
                    if tpath not in candidates:
                        candidates.append(tpath)
        self._items_total = len(candidates)
        walked_ids = {
            f"{self.connector_id}:{p.relative_to(root).as_posix()}" for p in candidates
        }
        synced = 0
        for p in candidates:
            try:
                st = p.stat()
                if st.st_size > MAX_FILE_BYTES:
                    continue
                mtime = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc)
                if since is not None and mtime < since:
                    continue
                title, extra = p.stem, {}
                doc_type = "document"
                if p in gobd:
                    tname, topts = gobd[p]
                    title, text, extra = datev.parse_gobd_table(tname, p, topts)
                    doc_type = "datev_export"
                elif p.suffix.lower() == ".csv" and datev.is_extf(p):
                    title, text, extra = datev.parse_extf(p)
                    doc_type = "datev_export"
                else:
                    text = _EXTRACTORS[p.suffix.lower()](p)
            except Exception as exc:  # noqa: BLE001 - defekte Datei nie den Sync stoppen
                logger.warning("Ordner-Connector: %s übersprungen (%s)", p, exc)
                continue
            if not text.strip():
                continue
            rel = p.relative_to(root).as_posix()
            synced += 1
            yield Document(
                doc_id=f"{self.connector_id}:{rel}",
                source=self.connector_id,
                doc_type=doc_type,
                content=text,
                title=title,
                timestamp=mtime,
                url=p.as_uri() if p.is_absolute() else None,
                metadata={
                    "path": rel,
                    "extension": p.suffix.lower(),
                    "size": st.st_size,
                    **extra,
                },
            )
        self._items_synced = synced
        # Erst nach vollständigem Durchlauf melden, sonst nie löschen.
        if not walk_errors:
            self._last_doc_ids = walked_ids

    def sync_status(self) -> SyncStatus:
        return SyncStatus(
            state="idle",
            items_synced=self._items_synced,
            items_total=self._items_total,
        )

    def mcp_tools(self) -> List[ToolSpec]:
        return []


# ---------------------------------------------------------------------------
# Gespeicherte Ordner: je Verzeichnis eine eigene Quelle ("folder-<id>")
# ---------------------------------------------------------------------------

FOLDERS_FILE = DEFAULT_CONFIG_DIR / "folders.json"
SAVED_PREFIX = "folder-"


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path.strip()))


def load_folders() -> List[Dict[str, str]]:
    try:
        data = json.loads(FOLDERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [f for f in data if isinstance(f, dict) and f.get("id") and f.get("path")]


def _save_folders(folders: List[Dict[str, str]]) -> None:
    FOLDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FOLDERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(folders, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FOLDERS_FILE)


def _make_class(entry: Dict[str, str]) -> type:
    fid, path = entry["id"], entry["path"]

    def __init__(self) -> None:  # noqa: N807
        FolderConnector.__init__(self, vault_path=path)

    def is_connected(self) -> bool:
        # Gespeicherte Ordner bleiben als Kachel sichtbar, auch wenn das
        # Netzlaufwerk gerade offline ist (Sync meldet dann einen Fehler).
        return bool(self._vault_path)

    def disconnect(self) -> None:
        remove_folder(fid)
        ConnectorRegistry._entries().pop(f"{SAVED_PREFIX}{fid}", None)
        FolderConnector.disconnect(self)

    return type(
        f"SavedFolder_{fid}",
        (FolderConnector,),
        {
            "connector_id": f"{SAVED_PREFIX}{fid}",
            "display_name": path,
            "folder_path": path,
            "strict": True,
            "__init__": __init__,
            "is_connected": is_connected,
            "disconnect": disconnect,
        },
    )


def register_saved_folders() -> None:
    """Gespeicherte Ordner als eigene Connector-Klassen registrieren (idempotent)."""
    for entry in load_folders():
        cid = f"{SAVED_PREFIX}{entry['id']}"
        if not ConnectorRegistry.contains(cid):
            ConnectorRegistry.register_value(cid, _make_class(entry))


def add_folder(path: str) -> str:
    """Ordner speichern und registrieren; liefert die Connector-ID.

    Ein bereits gespeicherter Pfad ergibt die vorhandene ID.
    """
    probe = FolderConnector(path)
    if not probe.is_connected():
        raise ValueError(f"Pfad nicht erreichbar oder nicht freigegeben: {path}")
    folders = load_folders()
    for f in folders:
        if _norm(f["path"]) == _norm(path):
            register_saved_folders()
            return f"{SAVED_PREFIX}{f['id']}"
    entry = {"id": uuid.uuid4().hex[:8], "path": path.strip()}
    _save_folders(folders + [entry])
    register_saved_folders()
    return f"{SAVED_PREFIX}{entry['id']}"


def remove_folder(fid: str) -> None:
    _save_folders([f for f in load_folders() if f["id"] != fid])
