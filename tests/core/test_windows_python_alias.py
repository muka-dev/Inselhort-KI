"""get_python_executable() must not pick the Windows Store alias stub."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from openjarvis.core.utils import get_python_executable

STUB = r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\python3.EXE"
REAL = r"C:\Python313\python.EXE"


@pytest.mark.parametrize(
    ("found", "expected"),
    [
        ({"python3": STUB, "python": REAL}, REAL),
        ({"python3": STUB}, STUB),
        (
            {"python3": "/usr/bin/python3", "python": "/usr/bin/python"},
            "/usr/bin/python3",
        ),
    ],
)
def test_prefers_a_real_interpreter_over_the_alias(found, expected):
    with patch("shutil.which", side_effect=found.get):
        assert get_python_executable() == expected
