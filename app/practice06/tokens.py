"""Student JWT codec. See the working isolated example, not an auth server."""

from .config import SecuritySettings

REQUIRED = ("sub", "iss", "aud", "iat", "nbf", "exp", "jti", "token_use")


class BadToken(ValueError):
    """Never expose the original library error or token to HTTP clients."""


def issue_access_token(user_id: int, settings: SecuritySettings) -> str:
    """HS256; typ JWT; sub canonical positive decimal string; UTC integer dates.

    iat=nbf=now, exp=now+900, random 32-lowercase-hex jti, token_use=access.
    Only REQUIRED payload fields, fixed issuer/audience, no password or role.
    """
    import jwt, secrets, time

    if type(user_id) != int or not 0 < user_id < 2**63:
        raise ValueError("invalid user")
    now = int(time.time())
    return jwt.encode(
        dict(
            sub=str(user_id),
            iss=settings.issuer,
            aud=settings.audience,
            iat=now,
            nbf=now,
            exp=now + 900,
            jti=secrets.token_hex(16),
            token_use="access",
        ),
        settings.key,
        algorithm="HS256",
    )


def read_access_token(token: str, settings: SecuritySettings) -> int:
    """Return verified user id or raise BadToken.

    Max4096 chars; only HS256, typ JWT and no other header keys. Verify MAC,
    required claims and fixed issuer/audience. Strict integer NumericDates,
    iat=nbf, exp-iat=900, no leeway. Canonical sub in SQLite positive-id range,
    jti exactly32 lowercase hex and token_use=access. Reject extra claims.
    Never select key/algorithm from untrusted header or disable verification.
    """
    import jwt, re

    try:
        if (
            not isinstance(token, str)
            or len(token) > 4096
            or not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+){2}", token)
        ):
            raise ValueError
        if jwt.get_unverified_header(token) != {"typ": "JWT", "alg": "HS256"}:
            raise ValueError
        c = jwt.decode(
            token,
            settings.key,
            algorithms=["HS256"],
            issuer=settings.issuer,
            audience=settings.audience,
            options={"require": list(REQUIRED), "strict_aud": True},
        )
        if (
            set(c) != set(REQUIRED)
            or c["token_use"] != "access"
            or not re.fullmatch("[a-f0-9]{32}", c["jti"])
        ):
            raise ValueError
        if (
            any(type(c[k]) != int for k in ("iat", "nbf", "exp"))
            or c["iat"] != c["nbf"]
            or c["exp"] - c["iat"] != 900
        ):
            raise ValueError
        if not re.fullmatch("[1-9][0-9]{0,18}", c["sub"]) or int(c["sub"]) >= 2**63:
            raise ValueError
        return int(c["sub"])
    except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
        raise BadToken("invalid access token") from None
