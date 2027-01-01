"""On-demand GPU for image jobs: start a Hetzner Cloud server, generate, delete.

Opt-in (INSELHORT_GPU_ENABLED=1). The API token lives only in the environment,
never in the repository. Every job needs an explicit confirm from the user.
"""

from __future__ import annotations

import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Callable, Mapping, Optional

import httpx

from openjarvis.image.backend import (
    ImageBackendError,
    ImageBackendUnavailable,
    ImageError,
    ImageTimeout,
)
from openjarvis.image.comfyui import ComfyUIBackend
from openjarvis.image.safety import validate_request

HCLOUD_API = "https://api.hetzner.cloud/v1"
JOB_LABEL = {"inselhort-gpu": "job"}
MAX_MINUTES_LIMIT = 15


class GpuNotConfirmed(ImageError):
    """The user has not confirmed the job and its cost."""


class GpuBusy(ImageError):
    """Another GPU job is running."""


@dataclass(frozen=True)
class GpuConfig:
    token: str
    server_type: str
    snapshot_id: int
    eur_per_hour: float
    base_url: str
    location: str = "nbg1"
    max_minutes: int = 10

    def __post_init__(self) -> None:
        if not 1 <= self.max_minutes <= MAX_MINUTES_LIMIT:
            raise ValueError(f"max_minutes muss 1 bis {MAX_MINUTES_LIMIT} sein")

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Optional["GpuConfig"]:
        if env.get("INSELHORT_GPU_ENABLED") != "1":
            return None
        try:
            return cls(
                token=env["HCLOUD_TOKEN"],
                server_type=env["INSELHORT_GPU_SERVER_TYPE"],
                snapshot_id=int(env["INSELHORT_GPU_SNAPSHOT_ID"]),
                eur_per_hour=float(env["INSELHORT_GPU_EUR_PER_HOUR"]),
                base_url=env["INSELHORT_GPU_BASE_URL"],
                location=env.get("INSELHORT_GPU_LOCATION", "nbg1"),
                max_minutes=int(env.get("INSELHORT_GPU_MAX_MINUTES", "10")),
            )
        except KeyError as exc:
            raise ValueError(f"Umgebungsvariable fehlt: {exc.args[0]}") from exc


class HetznerCloud:
    def __init__(
        self, token: str, transport: httpx.BaseTransport | None = None
    ) -> None:
        self._client = httpx.Client(
            base_url=HCLOUD_API,
            headers={"Authorization": f"Bearer {token}"},
            transport=transport,
            timeout=20.0,
        )

    def _call(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            resp = self._client.request(method, path, **kw)
        except httpx.TransportError as exc:
            raise ImageBackendUnavailable(f"Hetzner nicht erreichbar: {exc}") from exc
        if resp.status_code >= 400 and resp.status_code != 404:
            raise ImageBackendError(f"Hetzner API {resp.status_code} bei {path}")
        return resp

    def create(self, cfg: GpuConfig, name: str) -> int:
        resp = self._call(
            "POST",
            "/servers",
            json={
                "name": name,
                "server_type": cfg.server_type,
                "image": cfg.snapshot_id,
                "location": cfg.location,
                "labels": JOB_LABEL,
                "start_after_create": True,
            },
        )
        return int(resp.json()["server"]["id"])

    def status(self, server_id: int) -> str:
        return self._call("GET", f"/servers/{server_id}").json()["server"]["status"]

    def delete(self, server_id: int) -> None:
        self._call("DELETE", f"/servers/{server_id}")

    def leftover_ids(self) -> list[int]:
        resp = self._call(
            "GET", "/servers", params={"label_selector": "inselhort-gpu=job"}
        )
        return [int(s["id"]) for s in resp.json().get("servers", [])]


class HetznerGpuBackend:
    def __init__(
        self,
        cfg: GpuConfig,
        transport: httpx.BaseTransport | None = None,
        comfy_factory: Callable[[str], object] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        poll_s: float = 5.0,
    ) -> None:
        self._cfg = cfg
        self._transport = transport
        self._cloud = HetznerCloud(cfg.token, transport)
        self._comfy_factory = comfy_factory or (
            lambda url: ComfyUIBackend(base_url=url, transport=transport)
        )
        self._clock = clock
        self._sleep = sleep
        self._poll = poll_s
        self._lock = threading.Lock()

    def quote(self) -> dict:
        hours = math.ceil(self._cfg.max_minutes / 60)
        return {
            "server_type": self._cfg.server_type,
            "location": self._cfg.location,
            "max_minutes": self._cfg.max_minutes,
            "max_eur": round(self._cfg.eur_per_hour * hours, 2),
            "billing": "stündlich, jede angefangene Stunde zählt",
        }

    def generate(
        self, prompt: str, size: str, n: int, seed: int, *, confirm: bool
    ) -> list[bytes]:
        if not confirm:
            raise GpuNotConfirmed("Bitte Kosten bestätigen")
        validate_request(prompt=prompt, size=size, n=n)
        if not self._lock.acquire(blocking=False):
            raise GpuBusy("Ein GPU-Abruf läuft bereits")
        try:
            # Leftovers from a crashed earlier job would keep billing.
            for sid in self._cloud.leftover_ids():
                self._cloud.delete(sid)
            deadline = self._clock() + self._cfg.max_minutes * 60
            server_id = self._cloud.create(self._cfg, name="inselhort-gpu-job")
            try:
                self._wait_ready(server_id, deadline)
                comfy = self._comfy_factory(self._cfg.base_url)
                return comfy.generate(prompt, size, n, seed)  # type: ignore[attr-defined]
            finally:
                self._cloud.delete(server_id)
        finally:
            self._lock.release()

    def _wait_ready(self, server_id: int, deadline: float) -> None:
        while True:
            if self._clock() >= deadline:
                raise ImageTimeout("GPU-Server nicht rechtzeitig bereit")
            if self._cloud.status(server_id) == "running" and self._health():
                return
            self._sleep(self._poll)

    def _health(self) -> bool:
        try:
            with httpx.Client(transport=self._transport, timeout=5.0) as c:
                return c.get(f"{self._cfg.base_url}/system_stats").status_code == 200
        except httpx.TransportError:
            return False


def gpu_from_env() -> Optional[HetznerGpuBackend]:
    cfg = GpuConfig.from_env()
    return None if cfg is None else HetznerGpuBackend(cfg)
