"""Хешування повідомлень і порівняння дайджестів."""

import hashlib
from collections.abc import Callable


CHUNK_BYTES = 16_384

_HASH_FACTORIES = {
    "sha256": hashlib.sha256,
    "sha512": hashlib.sha512,
    "sha3-256": hashlib.sha3_256,
    "blake2b-256": lambda: hashlib.blake2b(digest_size=32),
    "blake2s-256": lambda: hashlib.blake2s(digest_size=32),
    "md5": lambda: hashlib.md5(usedforsecurity=False),
    "sha1": lambda: hashlib.sha1(usedforsecurity=False),
}


def prepare_operation(
    algorithm: str,
    data: bytes,
    mode: str = "whole",
) -> Callable[[], bytes]:
    """Підготувати дані для повторних вимірювань хешування."""
    if not isinstance(algorithm, str) or algorithm not in _HASH_FACTORIES:
        raise ValueError("unsupported hash algorithm")
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if mode not in ("whole", "chunked"):
        raise ValueError("unsupported hashing mode")

    factory = _HASH_FACTORIES[algorithm]
    if mode == "whole":
        chunks = (data,)
    else:
        chunks = tuple(
            data[offset:offset + CHUNK_BYTES]
            for offset in range(0, len(data), CHUNK_BYTES)
        )

    def operation() -> bytes:
        hasher = factory()
        for chunk in chunks:
            hasher.update(chunk)
        return hasher.digest()

    return operation


def hash_bytes(algorithm: str, data: bytes, mode: str = "whole") -> bytes:
    """Повернути дайджест повідомлення у вигляді байтів."""
    return prepare_operation(algorithm, data, mode)()


def hamming_bits(left: bytes, right: bytes) -> int:
    """Порахувати кількість бітів, якими відрізняються два дайджести."""
    if not isinstance(left, bytes) or not isinstance(right, bytes):
        raise TypeError("both inputs must be bytes")
    if not left or len(left) != len(right):
        raise ValueError("inputs must have equal nonzero lengths")

    return sum(
        (first ^ second).bit_count()
        for first, second in zip(left, right)
    )