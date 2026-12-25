from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings
from .errors import AppError

KEY_HELP = (
    "QUERYCRAFT_ENCRYPTION_KEY is missing or invalid. Run setup.bat, or generate a key with: "
    'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
)


def _fernet() -> Fernet:
    try:
        return Fernet(get_settings().encryption_key.encode())
    except ValueError as exc:
        raise RuntimeError(KEY_HELP) from exc


def check_encryption_key() -> None:
    _fernet()


def encrypt(value: str | None) -> str | None:
    return _fernet().encrypt(value.encode()).decode() if value else None


def decrypt(token: str | None) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise AppError(
            "A stored credential cannot be decrypted because the encryption key has changed. "
            "Enter the credential again.",
            409,
            "credential_unreadable",
        ) from exc


def redact(text: str, *secrets: str | None) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text
