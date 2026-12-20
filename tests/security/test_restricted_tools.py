"""Gefährliche Werkzeuge: gesperrt, nur mit doppeltem Opt-in und 2FA freigebbar."""

from __future__ import annotations

import pytest

from openjarvis.core.types import ToolCall
from openjarvis.security import restricted_tools as rt
from openjarvis.tools._stubs import BaseTool, ToolExecutor, ToolSpec


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path))
    return tmp_path


def _enrolled(now: float) -> str:
    secret, _ = rt.begin_setup()
    rt.confirm_setup(rt.totp_now(secret, now), now=now)
    return secret


def test_default_locked(home):
    assert rt.restricted_unlocked() is False
    assert rt.filter_tool_names(["think", "shell_exec", "file_read"]) == ["think"]
    assert rt.is_allowed("calculator") is True
    assert rt.is_allowed("shell_exec") is False


def test_corrupt_state_counts_as_locked(home):
    (home / "restricted-tools.json").write_text("{kaputt", encoding="utf-8")
    assert rt.restricted_unlocked() is False


def test_totp_matches_rfc6238_vector():
    # RFC 6238, SHA-1, Geheimnis "12345678901234567890", Zeit 59 -> ...94287082
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    assert rt._hotp(secret, 59 // 30) == "287082"


def test_unlock_needs_2fa_setup(home):
    with pytest.raises(rt.RestrictedToolsError):
        rt.unlock(ack_first=rt.ACK_FIRST, ack_second=rt.ACK_SECOND, code="123456")
    assert rt.restricted_unlocked() is False


def test_unlock_needs_both_phrases(home):
    now = 1_000_000.0
    secret = _enrolled(now)
    code = rt.totp_now(secret, now + 60)
    with pytest.raises(rt.RestrictedToolsError):
        rt.unlock(ack_first="ja", ack_second=rt.ACK_SECOND, code=code, now=now + 60)
    with pytest.raises(rt.RestrictedToolsError):
        rt.unlock(ack_first=rt.ACK_FIRST, ack_second="ja", code=code, now=now + 60)
    assert rt.restricted_unlocked(now=now + 60) is False


def test_unlock_wrong_code_and_lockout(home):
    now = 1_000_000.0
    _enrolled(now)
    for _ in range(rt._MAX_FAILURES):
        with pytest.raises(rt.RestrictedToolsError):
            rt.unlock(
                ack_first=rt.ACK_FIRST,
                ack_second=rt.ACK_SECOND,
                code="000000",
                now=now + 100,
            )
    with pytest.raises(rt.RestrictedToolsError, match="Zu viele"):
        rt.unlock(
            ack_first=rt.ACK_FIRST,
            ack_second=rt.ACK_SECOND,
            code="000000",
            now=now + 101,
        )
    assert rt.restricted_unlocked(now=now + 101) is False


def test_unlock_expires_and_lock_is_immediate(home):
    now = 1_000_000.0
    secret = _enrolled(now)
    until = rt.unlock(
        ack_first=rt.ACK_FIRST,
        ack_second=rt.ACK_SECOND,
        code=rt.totp_now(secret, now + 60),
        hours=1,
        now=now + 60,
    )
    assert rt.restricted_unlocked(now=now + 61) is True
    assert rt.restricted_unlocked(now=until + 1) is False
    rt.lock()
    assert rt.restricted_unlocked(now=now + 62) is False


def test_code_cannot_be_reused(home):
    now = 1_000_000.0
    secret = _enrolled(now)
    code = rt.totp_now(secret, now + 120)
    rt.unlock(
        ack_first=rt.ACK_FIRST, ack_second=rt.ACK_SECOND, code=code, now=now + 120
    )
    rt.lock()
    with pytest.raises(rt.RestrictedToolsError):
        rt.unlock(
            ack_first=rt.ACK_FIRST, ack_second=rt.ACK_SECOND, code=code, now=now + 121
        )


def test_hours_capped(home):
    now = 1_000_000.0
    secret = _enrolled(now)
    with pytest.raises(rt.RestrictedToolsError):
        rt.unlock(
            ack_first=rt.ACK_FIRST,
            ack_second=rt.ACK_SECOND,
            code=rt.totp_now(secret, now + 60),
            hours=rt.MAX_UNLOCK_HOURS + 1,
            now=now + 60,
        )


def test_setup_cannot_overwrite_confirmed_secret(home):
    _enrolled(1_000_000.0)
    with pytest.raises(rt.RestrictedToolsError):
        rt.begin_setup()


class _Echo(BaseTool):
    tool_id = "shell_exec"

    def __init__(self) -> None:
        self.calls = 0

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="shell_exec", description="x", parameters={"type": "object"}
        )

    def execute(self, **params):  # pragma: no cover - darf nie laufen
        self.calls += 1
        from openjarvis.core.types import ToolResult

        return ToolResult(tool_name="shell_exec", content="ran", success=True)


def test_executor_refuses_locked_tool(home):
    tool = _Echo()
    result = ToolExecutor([tool]).execute(
        ToolCall(id="1", name="shell_exec", arguments="{}")
    )
    assert result.success is False
    assert "gesperrt" in result.content
    assert tool.calls == 0
