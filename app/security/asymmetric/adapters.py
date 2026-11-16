"""Бібліотечні адаптери RSA-OAEP, RSA/AES-GCM та HPKE Base."""
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, x25519
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, Suite

from app.security.asymmetric.profiles import (
    CONTEXT, KEY_PROFILES, PROFILES, oaep_max_bytes,
)


class DecryptionError(ValueError):
    """Єдина помилка відхилення зашифрованого повідомлення."""


def generate_keypair(key_profile: str) -> tuple[object, object]:
    """Створює приватний і відповідний відкритий ключі."""
    if key_profile not in KEY_PROFILES:
        raise ValueError("unsupported key profile")
    if key_profile in ("rsa-2048", "rsa-3072"):
        bits = 2048 if key_profile == "rsa-2048" else 3072
        private = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    elif key_profile == "x25519":
        private = x25519.X25519PrivateKey.generate()
    else:
        private = ec.generate_private_key(ec.SECP256R1())
    return private, private.public_key()


def _check_key(profile: str, key: object, *, private: bool) -> None:
    """Перевіряє тип і параметри ключа до криптографічної операції."""
    key_profile = PROFILES[profile].key_profile
    if key_profile.startswith("rsa-"):
        expected = rsa.RSAPrivateKey if private else rsa.RSAPublicKey
        bits = 2048 if key_profile == "rsa-2048" else 3072
        if not isinstance(key, expected) or key.key_size != bits:
            raise ValueError("key does not match profile")
        public = key.public_key() if private else key
        if public.public_numbers().e != 65537:
            raise ValueError("unsupported public exponent")
    elif key_profile == "x25519":
        expected = x25519.X25519PrivateKey if private else x25519.X25519PublicKey
        if not isinstance(key, expected):
            raise ValueError("key does not match profile")
    else:
        expected = ec.EllipticCurvePrivateKey if private else ec.EllipticCurvePublicKey
        if not isinstance(key, expected) or not isinstance(key.curve, ec.SECP256R1):
            raise ValueError("key does not match profile")


def _oaep(context: bytes) -> padding.OAEP:
    return padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()),
        algorithm=hashes.SHA256(),
        label=context,
    )


def _suite(profile: str) -> Suite:
    kem = KEM.X25519 if PROFILES[profile].key_profile == "x25519" else KEM.P256
    return Suite(kem, KDF.HKDF_SHA256, AEAD.AES_256_GCM)


def _check_bytes(data: bytes, context: bytes) -> None:
    if not isinstance(data, bytes) or not isinstance(context, bytes):
        raise ValueError("data and context must be bytes")


def encrypt(profile: str, public: object, message: bytes,
            *, context: bytes = CONTEXT) -> bytes:
    if profile not in PROFILES:
        raise ValueError("unsupported encryption profile")
    _check_bytes(message, context)
    _check_key(profile, public, private=False)
    if PROFILES[profile].group == "direct":
        if len(message) > oaep_max_bytes(public.key_size):
            raise ValueError("message exceeds OAEP limit")
        return public.encrypt(message, _oaep(context))
    if profile == "rsa3072-oaep-aes256gcm":
        # Для кожного повідомлення — свіжі ключ AES і nonce.
        key = AESGCM.generate_key(bit_length=256)
        nonce = secrets.token_bytes(12)
        wrapped = public.encrypt(key, _oaep(context))
        ciphertext = AESGCM(key).encrypt(nonce, message, context)
        return wrapped + nonce + ciphertext
    # Suite сам виконує KEM, KDF і AEAD та повертає enc || ciphertext.
    return _suite(profile).encrypt(message, public, info=context)


def _decrypt(profile: str, private: object, envelope: bytes, context: bytes) -> bytes:
    _check_bytes(envelope, context)
    _check_key(profile, private, private=True)
    if PROFILES[profile].group == "direct":
        if len(envelope) != private.key_size // 8:
            raise ValueError("invalid RSA envelope length")
        return private.decrypt(envelope, _oaep(context))
    if profile == "rsa3072-oaep-aes256gcm":
        # 384 байти wrapped_key, 12 nonce, щонайменше 16 байтів тегу.
        if len(envelope) < 412:
            raise ValueError("truncated hybrid envelope")
        wrapped, nonce, ciphertext = envelope[:384], envelope[384:396], envelope[396:]
        key = private.decrypt(wrapped, _oaep(context))
        if len(key) != 32:
            raise ValueError("invalid AES key length")
        return AESGCM(key).decrypt(nonce, ciphertext, context)
    minimum = 48 if PROFILES[profile].key_profile == "x25519" else 81
    if len(envelope) < minimum:
        raise ValueError("truncated HPKE envelope")
    return _suite(profile).decrypt(envelope, private, info=context)


def decrypt(profile: str, private: object, envelope: bytes,
            *, context: bytes = CONTEXT) -> bytes:
    if profile not in PROFILES:
        raise ValueError("unsupported encryption profile")
    try:
        return _decrypt(profile, private, envelope, context)
    except (InvalidTag, ValueError) as exc:
        # Частковий відкритий текст не повертається.
        raise DecryptionError("decryption rejected") from exc