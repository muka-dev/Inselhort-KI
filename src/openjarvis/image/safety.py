"""Limits and no-egress checks for image requests."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from openjarvis.image.backend import ImageInvalidRequest

MAX_PROMPT_CHARS = 2000
MAX_SIDE = 1024
MAX_IMAGES = 2


def validate_base_url(url: str) -> str:
    """Accept only loopback or private-network service URLs."""
    host = urlparse(url).hostname or ""
    if host == "localhost":
        return url
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError(f"Bild-Dienst muss lokal oder im LAN liegen: {host}")
    if addr.is_loopback or addr.is_private:
        return url
    raise ValueError(f"Bild-Dienst muss lokal oder im LAN liegen: {host}")


def validate_request(prompt: str, size: str, n: int) -> None:
    if not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise ImageInvalidRequest("Prompt leer oder zu lang")
    try:
        width, height = (int(v) for v in size.split("x"))
    except ValueError:
        raise ImageInvalidRequest(f"Größe ungültig: {size}")
    if not (0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE):
        raise ImageInvalidRequest(f"Größe über dem Limit {MAX_SIDE}px: {size}")
    if not 1 <= n <= MAX_IMAGES:
        raise ImageInvalidRequest(f"Anzahl muss 1 bis {MAX_IMAGES} sein")
