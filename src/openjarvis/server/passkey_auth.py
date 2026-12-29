"""Passkey (WebAuthn/FIDO2) login for the InselHort web interface.

Passkeys replace the pasted API key as the everyday login. The API key stays
as the fallback and as the recovery path: whoever holds it can sign in and
register a new passkey after a lost security key. No cloud service is involved.

Passkeys are phishing-resistant, but they are NOT post-quantum (ECDSA/EdDSA
signatures). See the crypto plan in the InselHort plan repo, docs/krypto.md.

Verification uses the maintained ``webauthn`` (py_webauthn) library. Nothing
here is hand-rolled cryptography. Hardware behaviour (real keys, PIN, touch)
is not covered by the automated tests and needs an acceptance run.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

CHALLENGE_TTL_SECONDS = 300
SESSION_TTL_SECONDS = 12 * 3600
RP_NAME = "InselHort"
USER_NAME = "inselhort-admin"


class PasskeyError(Exception):
    """Refused passkey operation. ``message`` is safe to show the customer."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class PasskeyStore:
    """Credentials in one JSON file, written atomically with mode 0600."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def _read(self) -> List[Dict[str, Any]]:
        if not self._path.exists():
            return []
        return list(
            json.loads(self._path.read_text(encoding="utf-8")).get("credentials", [])
        )

    def _write(self, credentials: List[Dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"credentials": credentials}, fh, indent=2)
        os.replace(tmp, self._path)

    def all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return self._read()

    def add(self, credential: Dict[str, Any]) -> None:
        with self._lock:
            creds = self._read()
            creds.append(credential)
            self._write(creds)

    def remove(self, credential_id: str) -> bool:
        with self._lock:
            creds = self._read()
            kept = [c for c in creds if c["id"] != credential_id]
            if len(kept) == len(creds):
                return False
            self._write(kept)
            return True

    def update_sign_count(self, credential_id: str, sign_count: int) -> None:
        with self._lock:
            creds = self._read()
            for c in creds:
                if c["id"] == credential_id:
                    c["sign_count"] = sign_count
            self._write(creds)


class PasskeyAuth:
    """Registration, login and in-memory sessions for passkeys.

    ``origin`` is the exact browser origin, for example ``https://inselhort.local:8443``.
    Passkeys need a secure context (HTTPS or localhost). Without a configured
    origin, passkeys stay disabled and every passkey call is refused.
    """

    def __init__(self, store: PasskeyStore, origin: str = "") -> None:
        self.store = store
        self.origin = origin.rstrip("/")
        self.rp_id = urlparse(self.origin).hostname or ""
        self._pending: Dict[str, tuple[bytes, float]] = {}
        self._sessions: Dict[str, float] = {}
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.origin and self.rp_id)

    def has_credentials(self) -> bool:
        return bool(self.store.all())

    def _require_enabled(self) -> None:
        if not self.enabled:
            raise PasskeyError("Passkeys sind auf diesem Gerät nicht eingerichtet.")

    # --- challenges ---------------------------------------------------------

    def _new_challenge(self, purpose: str) -> bytes:
        challenge = secrets.token_bytes(32)
        with self._lock:
            self._pending[purpose] = (challenge, time.time() + CHALLENGE_TTL_SECONDS)
        return challenge

    def _take_challenge(self, purpose: str, credential: Dict[str, Any]) -> bytes:
        """Pop the pending challenge once; raise if missing, expired or not matching."""
        with self._lock:
            entry = self._pending.pop(purpose, None)
        if entry is None or entry[1] < time.time():
            raise PasskeyError("Die Anmeldung ist abgelaufen. Bitte erneut versuchen.")
        challenge, _ = entry
        client_data = json.loads(
            base64url_to_bytes(credential["response"]["clientDataJSON"]).decode("utf-8")
        )
        if client_data.get("challenge") != _b64url(challenge):
            raise PasskeyError("Die Anmeldung stimmt nicht. Bitte erneut versuchen.")
        return challenge

    # --- registration -------------------------------------------------------

    def registration_options(self) -> Dict[str, Any]:
        self._require_enabled()
        challenge = self._new_challenge("register")
        exclude = [
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["id"]))
            for c in self.store.all()
        ]
        options = generate_registration_options(
            rp_id=self.rp_id,
            rp_name=RP_NAME,
            user_name=USER_NAME,
            user_id=USER_NAME.encode("utf-8"),
            challenge=challenge,
            exclude_credentials=exclude,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.DISCOURAGED,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
        )
        return json.loads(options_to_json(options))

    def register(self, credential: Dict[str, Any], label: str = "") -> Dict[str, str]:
        self._require_enabled()
        challenge = self._take_challenge("register", credential)
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=self.rp_id,
            expected_origin=self.origin,
            require_user_verification=True,
        )
        cred_id = _b64url(verified.credential_id)
        if any(c["id"] == cred_id for c in self.store.all()):
            raise PasskeyError("Dieser Schlüssel ist schon eingerichtet.")
        entry = {
            "id": cred_id,
            "public_key": _b64url(verified.credential_public_key),
            "sign_count": verified.sign_count,
            "label": (label or "Passkey").strip()[:60],
            "created": time.strftime("%Y-%m-%d", time.gmtime()),
        }
        self.store.add(entry)
        return {"id": cred_id, "label": entry["label"]}

    # --- login --------------------------------------------------------------

    def login_options(self) -> Dict[str, Any]:
        self._require_enabled()
        creds = self.store.all()
        if not creds:
            raise PasskeyError("Es ist noch kein Passkey eingerichtet.")
        challenge = self._new_challenge("login")
        options = generate_authentication_options(
            rp_id=self.rp_id,
            challenge=challenge,
            allow_credentials=[
                PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["id"]))
                for c in creds
            ],
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        return json.loads(options_to_json(options))

    def login(self, credential: Dict[str, Any]) -> str:
        self._require_enabled()
        challenge = self._take_challenge("login", credential)
        cred_id = credential.get("id", "")
        stored = next((c for c in self.store.all() if c["id"] == cred_id), None)
        if stored is None:
            raise PasskeyError("Dieser Schlüssel ist hier nicht eingerichtet.")
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=self.rp_id,
            expected_origin=self.origin,
            credential_public_key=base64url_to_bytes(stored["public_key"]),
            credential_current_sign_count=int(stored["sign_count"]),
            require_user_verification=True,
        )
        self.store.update_sign_count(cred_id, verified.new_sign_count)
        return self.issue_session()

    def remove(self, credential_id: str) -> bool:
        return self.store.remove(credential_id)

    # --- sessions -----------------------------------------------------------

    def issue_session(self) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = time.time() + SESSION_TTL_SECONDS
        return token

    def valid_session(self, token: Optional[str]) -> bool:
        if not token:
            return False
        with self._lock:
            expiry = self._sessions.get(token)
            if expiry is None:
                return False
            if expiry < time.time():
                del self._sessions[token]
                return False
            return True

    def revoke(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(token, None)
