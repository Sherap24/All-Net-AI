"""Password hashing (stdlib scrypt) and signed bearer / media tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Optional

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 64

_AUTH_SALT = "allnet-auth-v1"
_MEDIA_SALT = "allnet-media-v1"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=dklen, maxmem=64 * 1024 * 1024
    )


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_DKLEN)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = _unb64(digest)
        actual = _scrypt(password, _unb64(salt), int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# A hash to verify against when the email is unknown, so login timing does not
# reveal which emails have accounts.
DUMMY_HASH = hash_password("not-a-real-password-for-timing")


class TokenSigner:
    def __init__(self, secret_key: str, auth_ttl_s: int, media_ttl_s: int):
        self._auth = URLSafeTimedSerializer(secret_key, salt=_AUTH_SALT)
        self._media = URLSafeTimedSerializer(secret_key, salt=_MEDIA_SALT)
        self.auth_ttl_s = auth_ttl_s
        self.media_ttl_s = media_ttl_s

    def auth_token(self, user_id: str) -> str:
        return self._auth.dumps({"uid": user_id})

    def read_auth_token(self, token: str) -> Optional[str]:
        try:
            data = self._auth.loads(token, max_age=self.auth_ttl_s)
        except (BadSignature, SignatureExpired):
            return None
        return data.get("uid") if isinstance(data, dict) else None

    def media_token(self, user_id: str, session_id: str) -> str:
        """Short-lived token valid only for one session's media."""
        return self._media.dumps({"uid": user_id, "sid": session_id})

    def read_media_token(self, token: str, session_id: str) -> Optional[str]:
        try:
            data = self._media.loads(token, max_age=self.media_ttl_s)
        except (BadSignature, SignatureExpired):
            return None
        if not isinstance(data, dict) or data.get("sid") != session_id:
            return None
        return data.get("uid")
