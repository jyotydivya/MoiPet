"""moipet:// URL scheme. Serves the built React app, qwebchannel.js and *validated* character-pack assets from inside Python.

This avoids an HTTP server and avoids file:// (where ES modules are blocked). Nothing outside the allow-listed roots is reachable.
"""
from __future__ import annotations
import logging, mimetypes
from pathlib import Path
from urllib.parse import unquote
from PySide6.QtCore import QBuffer, QByteArray, QFile, QIODevice
from PySide6.QtWebEngineCore import QWebEngineUrlScheme, QWebEngineUrlSchemeHandler, QWebEngineUrlRequestJob

from backend.characters.manager import CharacterManager, PackError

log = logging.getLogger("moipet.scheme")
SCHEME = b"moipet"
MIME = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml", ".webp": "image/webp",
        ".png": "image/png", ".glb": "model/gltf-binary", ".wav": "audio/wav", ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".json": "application/json", ".wasm": "application/wasm", ".map": "application/json"}


def register_scheme() -> None:
    """Must run before QApplication is created."""
    s = QWebEngineUrlScheme(SCHEME)
    s.setSyntax(QWebEngineUrlScheme.Syntax.HostAndPort)
    s.setDefaultPort(-1)
    s.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.LocalAccessAllowed |
               QWebEngineUrlScheme.Flag.CorsEnabled | QWebEngineUrlScheme.Flag.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(s)


class MoipetSchemeHandler(QWebEngineUrlSchemeHandler):
    def __init__(self, dist: Path, characters: CharacterManager, parent=None) -> None:
        super().__init__(parent)
        self.dist, self.characters = Path(dist).resolve(), characters

    def resolve(self, path: str) -> tuple[bytes, str] | None:
        """Returns (data, mime) or None. Pure function of the path, so it is unit-testable without a browser."""
        path = unquote(path).lstrip("/")
        if path == "qwebchannel.js":
            f = QFile(":/qtwebchannel/qwebchannel.js")
            if f.open(QIODevice.OpenModeFlag.ReadOnly):
                data = bytes(f.readAll()); f.close()
                return data, "text/javascript"
            return None
        if path.startswith("pack/"):
            parts = path.split("/", 2)
            if len(parts) != 3:
                return None
            try:
                p = self.characters.resolve_asset(parts[1], parts[2])
            except PackError:
                return None
            return p.read_bytes(), MIME.get(p.suffix.lower(), mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        rel = path or "index.html"
        p = (self.dist / rel).resolve()
        if self.dist not in p.parents or not p.is_file():
            return None
        return p.read_bytes(), MIME.get(p.suffix.lower(), "application/octet-stream")

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
        url = job.requestUrl()
        res = self.resolve(url.path()) if url.host() == "app" else None
        if res is None:
            log.info("blocked/missing %s", url.path()[:80])
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        data, mime = res
        buf = QBuffer(job)
        buf.setData(QByteArray(data))
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(mime.encode(), buf)
