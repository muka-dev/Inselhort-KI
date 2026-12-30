"""Guardrails for the image backend: no egress, bounded requests."""

import pytest

from openjarvis.image.safety import (
    ImageInvalidRequest,
    validate_base_url,
    validate_request,
)


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:8188", "http://localhost:8188", "http://192.168.1.20:8188"],
)
def test_local_and_lan_urls_are_accepted(url: str) -> None:
    assert validate_base_url(url) == url


@pytest.mark.parametrize(
    "url",
    ["https://api.openai.com", "http://8.8.8.8:8188", "http://example.com"],
)
def test_public_hosts_are_refused(url: str) -> None:
    with pytest.raises(ValueError):
        validate_base_url(url)


def test_valid_request_passes() -> None:
    validate_request(prompt="ein Leuchtturm", size="1024x1024", n=1)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"prompt": "", "size": "1024x1024", "n": 1},
        {"prompt": "x" * 2001, "size": "1024x1024", "n": 1},
        {"prompt": "x", "size": "4096x4096", "n": 1},
        {"prompt": "x", "size": "banana", "n": 1},
        {"prompt": "x", "size": "1024x1024", "n": 3},
    ],
)
def test_invalid_requests_are_refused(kwargs: dict) -> None:
    with pytest.raises(ImageInvalidRequest):
        validate_request(**kwargs)
