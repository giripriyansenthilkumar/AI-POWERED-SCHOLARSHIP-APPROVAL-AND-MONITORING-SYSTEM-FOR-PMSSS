from datetime import datetime, timedelta, timezone
from functools import lru_cache
import logging
from pathlib import Path
from typing import Any, Literal, Optional
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings
from app.schemas.auth import TokenPayload

logger = logging.getLogger(__name__)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class TokenError(Exception):
    """Raised when a JWT token is invalid, expired, or has an unexpected type."""


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return pwd_context.hash(password)


def _load_key_material(raw_value: Optional[str]) -> Optional[str]:
    """Normalize inline PEM strings or load PEM contents from a file path."""
    if not raw_value:
        return None
    normalized = raw_value.strip().replace("\\n", "\n")
    if "-----BEGIN " in normalized:
        return normalized
    candidate = Path(normalized)
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")
    return None


@lru_cache
def _ephemeral_rsa_keypair() -> tuple[str, str]:
    """Generate an in-memory RSA-2048 keypair when RS256 is active without PEM keys."""
    logger.warning(
        "JWT_ALGORITHM is %s but no RSA PEM keys were configured; "
        "generating an ephemeral in-memory RSA keypair for this process.",
        settings.JWT_ALGORITHM,
    )
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    public_pem = (
        private_key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )
    return private_pem, public_pem


def _derive_public_pem(private_pem: str) -> str:
    """Derive a PEM-encoded public key from a PEM-encoded private key."""
    private_key = serialization.load_pem_private_key(
        private_pem.encode("utf-8"),
        password=None,
    )
    return (
        private_key.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode("utf-8")
    )


def _get_signing_key() -> str:
    """Return the cryptographic key used to sign JWTs for the configured algorithm."""
    algorithm = settings.JWT_ALGORITHM.upper()
    if algorithm.startswith("RS") or algorithm.startswith("PS"):
        private_pem = _load_key_material(settings.JWT_PRIVATE_KEY) or _load_key_material(
            settings.JWT_SECRET_KEY
        )
        if private_pem:
            return private_pem
        ephemeral_private, _ = _ephemeral_rsa_keypair()
        return ephemeral_private
    return settings.JWT_SECRET_KEY


def _get_verification_key() -> str:
    """Return the cryptographic key used to verify JWT signatures."""
    algorithm = settings.JWT_ALGORITHM.upper()
    if algorithm.startswith("RS") or algorithm.startswith("PS"):
        public_pem = _load_key_material(settings.JWT_PUBLIC_KEY)
        if public_pem:
            return public_pem
        private_pem = _load_key_material(settings.JWT_PRIVATE_KEY) or _load_key_material(
            settings.JWT_SECRET_KEY
        )
        if private_pem:
            return _derive_public_pem(private_pem)
        _, ephemeral_public = _ephemeral_rsa_keypair()
        return ephemeral_public
    return settings.JWT_SECRET_KEY


def _create_token(
    subject: str | UUID,
    role: str,
    token_type: Literal["access", "refresh"],
    expires_delta: timedelta,
    additional_claims: Optional[dict[str, Any]] = None,
) -> str:
    """Create and sign a JWT access or refresh token."""
    now = datetime.now(timezone.utc)
    expire = now + expires_delta
    payload: dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "jti": str(uuid4()),
    }
    if additional_claims:
        for key, value in additional_claims.items():
            if key not in {"sub", "role", "type", "exp"}:
                payload[key] = value
    return jwt.encode(
        payload,
        _get_signing_key(),
        algorithm=settings.JWT_ALGORITHM,
    )


def create_access_token(
    subject: str | UUID,
    role: str,
    expires_delta: Optional[timedelta] = None,
    additional_claims: Optional[dict[str, Any]] = None,
) -> str:
    """Create a short-lived JWT access token."""
    delta = expires_delta or timedelta(
        minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    )
    return _create_token(
        subject=subject,
        role=role,
        token_type="access",
        expires_delta=delta,
        additional_claims=additional_claims,
    )


def create_refresh_token(
    subject: str | UUID,
    role: str,
    expires_delta: Optional[timedelta] = None,
    additional_claims: Optional[dict[str, Any]] = None,
) -> str:
    """Create a long-lived JWT refresh token."""
    delta = expires_delta or timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
    return _create_token(
        subject=subject,
        role=role,
        token_type="refresh",
        expires_delta=delta,
        additional_claims=additional_claims,
    )


def decode_token(
    token: str,
    expected_type: Optional[Literal["access", "refresh"]] = None,
) -> TokenPayload:
    """Decode and validate a JWT token, returning its typed TokenPayload."""
    try:
        raw_payload = jwt.decode(
            token,
            _get_verification_key(),
            algorithms=[settings.JWT_ALGORITHM],
        )
        payload = TokenPayload.model_validate(raw_payload)
    except ExpiredSignatureError as exc:
        raise TokenError("Token has expired") from exc
    except (JWTError, ValueError) as exc:
        raise TokenError("Could not validate token credentials") from exc

    if expected_type is not None and payload.type != expected_type:
        raise TokenError(
            f"Invalid token type '{payload.type}'; expected '{expected_type}'"
        )
    return payload


def verify_token(
    token: str,
    token_type: Literal["access", "refresh"] = "access",
) -> TokenPayload:
    """Verify a JWT token matches the expected type and return its payload."""
    return decode_token(token, expected_type=token_type)


__all__ = [
    "TokenError",
    "TokenPayload",
    "create_access_token",
    "create_refresh_token",
    "decode_token",
    "get_password_hash",
    "pwd_context",
    "verify_password",
    "verify_token",
]
