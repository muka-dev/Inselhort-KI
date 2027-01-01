"""On-demand Hetzner GPU: confirm gate, cost quote, cleanup, deadline."""

import json
import math

import httpx
import pytest

from openjarvis.image.backend import ImageBackendUnavailable, ImageTimeout
from openjarvis.image.gpu import (
    GpuBusy,
    GpuConfig,
    GpuNotConfirmed,
    HetznerGpuBackend,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"data"


def _cfg(**over) -> GpuConfig:
    base = dict(
        token="test-token",
        server_type="gpu-test",
        snapshot_id=42,
        location="nbg1",
        eur_per_hour=1.5,
        max_minutes=10,
        base_url="http://10.8.0.2:8188",
    )
    base.update(over)
    return GpuConfig(**base)


class _Comfy:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error

    def generate(self, prompt, size, n, seed):
        if self.error:
            raise self.error
        return [PNG] * n


class _Cloud:
    """Fake Hetzner Cloud API and ComfyUI health endpoint."""

    def __init__(self, status="running", health=True):
        self.status, self.health = status, health
        self.calls: list[tuple[str, str]] = []
        self.created: dict | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, request.url.path))
        if request.url.host == "api.hetzner.cloud":
            if request.method == "POST" and request.url.path == "/v1/servers":
                self.created = json.loads(request.content)
                return httpx.Response(
                    201, json={"server": {"id": 7, "status": "initializing"}}
                )
            if request.method == "GET" and request.url.path == "/v1/servers/7":
                return httpx.Response(
                    200, json={"server": {"id": 7, "status": self.status}}
                )
            if request.method == "DELETE" and request.url.path == "/v1/servers/7":
                return httpx.Response(200, json={"action": {}})
            if request.method == "GET" and request.url.path == "/v1/servers":
                return httpx.Response(200, json={"servers": [{"id": 9}]})
            if request.method == "DELETE" and request.url.path == "/v1/servers/9":
                return httpx.Response(200, json={"action": {}})
        if request.url.path == "/system_stats":
            return httpx.Response(200 if self.health else 503, json={})
        return httpx.Response(404)

    def deleted(self) -> bool:
        return ("DELETE", "/v1/servers/7") in self.calls


def _backend(cloud: _Cloud, comfy=None, clock=None, cfg=None) -> HetznerGpuBackend:
    return HetznerGpuBackend(
        cfg or _cfg(),
        transport=httpx.MockTransport(cloud),
        comfy_factory=lambda url: comfy or _Comfy(),
        clock=clock or (lambda: 0.0),
        sleep=lambda s: None,
    )


def test_quote_rounds_billing_up_to_started_hour() -> None:
    q = _backend(_Cloud()).quote()
    assert q["max_eur"] == pytest.approx(1.5)
    assert q["max_minutes"] == 10
    assert q["server_type"] == "gpu-test"


def test_quote_is_per_started_hour_for_longer_cap() -> None:
    cfg = _cfg(max_minutes=15, eur_per_hour=2.0)
    assert _backend(_Cloud(), cfg=cfg).quote()["max_eur"] == pytest.approx(
        2.0 * math.ceil(15 / 60)
    )


def test_refuses_without_confirm_and_touches_no_api() -> None:
    cloud = _Cloud()
    with pytest.raises(GpuNotConfirmed):
        _backend(cloud).generate("Leuchtturm", "512x512", 1, 0, confirm=False)
    assert cloud.calls == []


def test_creates_waits_generates_and_deletes() -> None:
    cloud = _Cloud()
    images = _backend(cloud).generate("Leuchtturm", "512x512", 1, 0, confirm=True)
    assert images == [PNG]
    assert cloud.created["image"] == 42
    assert cloud.created["server_type"] == "gpu-test"
    assert cloud.created["location"] == "nbg1"
    assert cloud.created["labels"] == {"inselhort-gpu": "job"}
    assert cloud.deleted()


def test_deletes_server_even_when_generation_fails() -> None:
    cloud = _Cloud()
    comfy = _Comfy(error=ImageBackendUnavailable("refused"))
    with pytest.raises(ImageBackendUnavailable):
        _backend(cloud, comfy=comfy).generate("x", "512x512", 1, 0, confirm=True)
    assert cloud.deleted()


def test_deadline_passes_and_still_deletes() -> None:
    cloud = _Cloud(status="initializing")
    ticks = iter(range(0, 10_000, 120))
    backend = _backend(cloud, clock=lambda: float(next(ticks)))
    with pytest.raises(ImageTimeout):
        backend.generate("x", "512x512", 1, 0, confirm=True)
    assert cloud.deleted()


def test_sweep_removes_leftover_job_servers_first() -> None:
    cloud = _Cloud()
    _backend(cloud).generate("x", "512x512", 1, 0, confirm=True)
    assert ("GET", "/v1/servers") in cloud.calls
    assert ("DELETE", "/v1/servers/9") in cloud.calls


def test_second_job_while_busy_is_refused() -> None:
    backend = _backend(_Cloud())
    assert backend._lock.acquire(blocking=False)
    try:
        with pytest.raises(GpuBusy):
            backend.generate("x", "512x512", 1, 0, confirm=True)
    finally:
        backend._lock.release()


def test_config_caps_minutes_at_fifteen() -> None:
    with pytest.raises(ValueError):
        _cfg(max_minutes=16)


def test_from_env_disabled_by_default() -> None:
    assert GpuConfig.from_env({}) is None


def test_from_env_requires_token_and_snapshot() -> None:
    env = {
        "INSELHORT_GPU_ENABLED": "1",
        "INSELHORT_GPU_SERVER_TYPE": "t",
        "INSELHORT_GPU_SNAPSHOT_ID": "42",
        "INSELHORT_GPU_EUR_PER_HOUR": "1.5",
        "INSELHORT_GPU_BASE_URL": "http://10.8.0.2:8188",
    }
    with pytest.raises(ValueError, match="HCLOUD_TOKEN"):
        GpuConfig.from_env(env)
    cfg = GpuConfig.from_env({**env, "HCLOUD_TOKEN": "x"})
    assert cfg is not None and cfg.location == "nbg1" and cfg.max_minutes == 10
