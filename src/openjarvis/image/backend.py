"""Backend protocol and error classes for image generation."""

from __future__ import annotations

from typing import Protocol


class ImageError(Exception):
    """Base class for image generation failures."""


class ImageDisabled(ImageError):
    """Image generation is switched off in the configuration."""


class ImageBackendUnavailable(ImageError):
    """The image service is not reachable."""


class ImageTimeout(ImageError):
    """The image job did not finish in time."""


class ImageBackendError(ImageError):
    """The image service answered with an error or unusable output."""


class ImageInvalidRequest(ImageError):
    """The request violates the limits (size, count, prompt length)."""


class ImageBackend(Protocol):
    def generate(
        self, prompt: str, size: str, n: int, seed: int
    ) -> list[bytes]: ...
