"""HMAC 서명. 토큰에는 만료 시각과 서명만 담는다 (R22)."""

import hashlib
import hmac
import json
import time
from typing import Literal

from backend.core.config import settings

Purpose = Literal["identity", "masking", "approval"]

DAY = 24 * 60 * 60
HOUR = 60 * 60


def now() -> int:
    """현재 시각(초). 테스트에서 바꾼다."""
    return int(time.time())


def _mac(purpose: Purpose, data: object, expires: int) -> str:
    body = json.dumps(
        {"purpose": purpose, "expires": expires, "data": data},
        sort_keys=True,
        ensure_ascii=False,
    )
    key = bytes.fromhex(settings.HMAC_SECRET_KEY.get_secret_value())
    return hmac.new(
        key, body.encode("utf-8", "surrogatepass"), hashlib.sha256
    ).hexdigest()


def sign(purpose: Purpose, data: object, lifetime: int) -> str:
    """lifetime초 뒤에 만료되는 토큰을 만든다."""
    expires = now() + lifetime
    return f"{expires}.{_mac(purpose, data, expires)}"


def verify(purpose: Purpose, data: object, token: str | None) -> bool:
    """용도와 내용이 같고 만료되지 않은 토큰인지 확인한다."""
    expires, _, mac = (token or "").partition(".")
    if not (expires.isascii() and expires.isdigit() and len(expires) <= 20):
        return False
    expected = _mac(purpose, data, int(expires))
    same = hmac.compare_digest(mac.encode("utf-8", "surrogatepass"), expected.encode())
    return same and now() < int(expires)
