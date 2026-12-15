"""보호자 이메일 봉투 암호화(S79) — 옛 `whymath_backend.api._crypto`에서 두 클래스만 복사했다.

옛 모듈은 `golden/LEGACY_MANIFEST.txt`에 있어 새 import가 금지다(GOLD-17). 그래서 골든이 쓰는
AES-256-GCM 봉투(`SecretCipher`)와 키 회전(`MultiKeyCipher`)만 같은 규칙으로 옮겼다
(`golden/HARVEST.md` S79 줄). 옛 코드와 다른 점은 하나다 — **키가 없으면 평문으로 폴백하지 않는다.**
보호자 이메일은 미성년자 개인정보와 묶이므로 키 미설정은 조용한 평문 저장이 아니라 거부다.

키 출처: 환경변수 `PILOT_GUARDIAN_EMAIL_KEY`(base64 32바이트) · 회전 중 옛 키는
`PILOT_GUARDIAN_EMAIL_FALLBACK_KEYS`(쉼표 구분 · 복호 전용).
"""

from __future__ import annotations

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_KEY_BYTES = 32  # AES-256
_NONCE_BYTES = 12  # 96비트 — GCM 표준 권장 nonce 길이

KEY_ENV = "PILOT_GUARDIAN_EMAIL_KEY"
FALLBACK_ENV = "PILOT_GUARDIAN_EMAIL_FALLBACK_KEYS"


class CipherNotConfiguredError(RuntimeError):
    """암호화 키가 없다 — 평문 저장 대신 거부한다(fail-closed)."""


class SecretCipher:
    """AES-256-GCM 봉투 암호화기. 매 암호화마다 새 nonce를 뽑아 같은 평문도 다른 암호문이 된다."""

    def __init__(self, key: bytes) -> None:
        if len(key) != _KEY_BYTES:
            raise ValueError(f"AES-256 키는 {_KEY_BYTES}바이트여야 합니다(받음: {len(key)}바이트)")
        self._aesgcm = AESGCM(key)

    def encrypt(self, plaintext: str) -> tuple[bytes, bytes]:
        """평문 → (암호문, nonce). 암호문에 GCM 인증 태그가 들어 있어 변조를 잡는다."""
        nonce = os.urandom(_NONCE_BYTES)
        return self._aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None), nonce

    def decrypt(self, ciphertext: bytes, nonce: bytes) -> str:
        """(암호문, nonce) → 평문. 변조·다른 키면 InvalidTag(조용히 넘어가지 않는다)."""
        return self._aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")


class MultiKeyCipher:
    """키 회전용 — 암호화는 항상 primary, 복호는 primary → fallbacks 순서로 시도한다."""

    def __init__(self, primary: SecretCipher, fallbacks: list[SecretCipher] | None = None) -> None:
        self._primary = primary
        self._fallbacks = list(fallbacks or [])

    def encrypt(self, plaintext: str) -> tuple[bytes, bytes]:
        """항상 지금 키(primary)로 암호화한다."""
        return self._primary.encrypt(plaintext)

    def decrypt(self, ciphertext: bytes, nonce: bytes) -> str:
        """primary → fallbacks 순서로 복호. 다 실패하면 InvalidTag."""
        failures: list[str] = []
        for cipher in (self._primary, *self._fallbacks):
            try:
                return cipher.decrypt(ciphertext, nonce)
            except InvalidTag as exc:
                failures.append(type(exc).__name__)  # 다음 키로 — 다 실패하면 아래에서 올린다
        raise InvalidTag(
            f"어떤 키로도 복호하지 못했다({len(failures)}개 시도) — 변조이거나 회전 fallback 누락"
        )


def _key(raw: str) -> SecretCipher:
    """base64 문자열 하나를 키로 만든다. 모양이 틀리면 ValueError(부팅·첫 사용에서 시끄럽게)."""
    try:
        return SecretCipher(base64.b64decode(raw, validate=True))
    except binascii.Error as exc:
        raise ValueError(f"{KEY_ENV} 값이 base64가 아니다") from exc


def guardian_cipher() -> MultiKeyCipher:
    """환경변수에서 암호화기를 만든다. 키가 없으면 CipherNotConfiguredError(평문 폴백 없음)."""
    primary = os.environ.get(KEY_ENV, "").strip()
    if not primary:
        raise CipherNotConfiguredError(
            f"{KEY_ENV}가 비어 있다 — 보호자 이메일을 평문으로 저장하지 않으므로 초대를 거부한다"
        )
    fallbacks = [
        _key(part.strip()) for part in os.environ.get(FALLBACK_ENV, "").split(",") if part.strip()
    ]
    return MultiKeyCipher(_key(primary), fallbacks)
